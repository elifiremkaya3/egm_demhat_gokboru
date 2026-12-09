"""Harita düzenleyici: model kuralları, fare olaylarıyla arayüz ve komut satırı akışı."""

import json
import random

import matplotlib

matplotlib.use("Agg", force=True)  # testler pencere açmaz

import pytest  # noqa: E402
from matplotlib.backend_bases import MouseButton, MouseEvent  # noqa: E402

from conftest import ROOT  # noqa: E402
from ika.astar import astar, dijkstra_cost  # noqa: E402
from ika.editor import MODE_LABELS, EditorState, MapEditor  # noqa: E402
from ika.grid_map import GridMap, load_map  # noqa: E402
from ika.simulator import ObstacleEvent, Simulator, load_events  # noqa: E402
from ika.telemetry import Status  # noqa: E402


@pytest.fixture
def state():
    g = load_map(ROOT / "maps" / "harita_20x20.csv")
    ev = load_events(ROOT / "maps" / "dinamik_engeller.json", g)
    return EditorState(g, g.start, g.goal, ev)


# ------------------------------------------------------------ model
def test_initial_state_matches_files(state):
    assert state.start == (0, 0) and state.goal == (19, 19)
    assert len(state.obstacles) == 95
    assert state.dynamic == {(13, 3): 5, (10, 9): 12, (11, 9): 12, (5, 11): 24, (6, 11): 24}
    assert state.preview().cost == 38


def test_obstacle_add_remove_and_protected_cells(state):
    assert state.set_obstacle((0, 1), True) and (0, 1) in state.obstacles
    assert not state.set_obstacle((0, 1), True)  # zaten engel
    assert state.set_obstacle((0, 1), False) and (0, 1) not in state.obstacles
    assert not state.set_obstacle(state.start, True) and "engel konamaz" in state.message
    assert not state.set_obstacle(state.goal, True)
    assert not state.set_obstacle((25, 3), True)  # harita dışı


def test_obstacle_replaces_dynamic(state):
    assert state.set_obstacle((13, 3), True)
    assert (13, 3) in state.obstacles and (13, 3) not in state.dynamic


def test_move_start_and_goal(state):
    assert state.set_start((4, 1))  # engelli hücre: engel kaldırılır
    assert state.start == (4, 1) and (4, 1) not in state.obstacles
    assert state.set_goal((10, 9))  # dinamik engelli hücre: dinamik engel kaldırılır
    assert state.goal == (10, 9) and (10, 9) not in state.dynamic
    assert not state.set_start(state.goal) and "aynı hücre" in state.message
    assert not state.set_goal(state.start)


def test_dynamic_toggle_rules(state):
    assert state.toggle_dynamic((3, 0), 7) and state.dynamic[(3, 0)] == 7
    assert state.toggle_dynamic((3, 0), 7) and (3, 0) not in state.dynamic  # ikinci tık siler
    assert not state.toggle_dynamic((4, 1), 5)  # statik engel
    assert not state.toggle_dynamic(state.start, 5)
    assert not state.toggle_dynamic((3, 0), 0)  # geçersiz adım


def test_events_grouped_by_step(state):
    evs = state.events()
    assert [e.step for e in evs] == [5, 12, 24]
    assert evs[1].cells == ((10, 9), (11, 9))


def test_preview_is_recomputed_not_memorized(state):
    # Rota her düzenlemede baştan hesaplanır ve her seferinde Dijkstra ile aynı uzunluktadır.
    rng = random.Random(3)
    for _ in range(40):
        c = (rng.randrange(20), rng.randrange(20))
        state.set_obstacle(c, c not in state.obstacles)
        if rng.random() < 0.3:
            state.set_goal((rng.randrange(20), rng.randrange(20)))
        res = state.preview()
        ref = dijkstra_cost(state.grid(), state.start, state.goal)
        assert (res.cost == ref) if res.found else ref == float("inf")


def test_clear_reset_randomize(state):
    state.clear()
    assert not state.obstacles and not state.dynamic and state.preview().cost == 38
    state.reset()
    assert len(state.obstacles) == 95 and len(state.dynamic) == 5
    assert state.randomize(random.Random(11), density=0.3)
    assert state.preview().found and state.start not in state.obstacles and state.goal not in state.obstacles


def test_save_round_trip(state, tmp_path):
    state.set_goal((15, 3))
    state.toggle_dynamic((3, 0), 4)
    csv_p, json_p, ev_p = state.save(tmp_path)
    a, b = load_map(csv_p), load_map(json_p)
    assert a.obstacles == b.obstacles == state.obstacles
    assert a.goal == b.goal == (15, 3) and a.start == state.start
    evs = load_events(ev_p, a)
    assert {c: e.step for e in evs for c in e.cells} == state.dynamic
    assert json.loads(ev_p.read_text(encoding="utf-8"))["events"][0]["step"] == 4


def test_edited_scenario_runs_in_simulator(state):
    """Düzenleyicide yeni rotanın üstüne konan dinamik engel, durup yeniden planlatır."""
    state.clear()
    state.set_start((0, 10))
    state.set_goal((19, 10))
    path = state.preview().path
    state.toggle_dynamic(path[12], 3)  # rotanın ortasına, 3. adımda belirecek
    sim = Simulator(state.grid(), state.start, state.goal, state.events()).run()
    assert sim.success and len(sim.replans) == 1
    assert path[12] not in sim.frames[-1].traveled


# ------------------------------------------------------------ arayüz (Agg, fare olayları taklit edilir)
@pytest.fixture
def editor(state, tmp_path):
    ed = MapEditor(state, save_dir=tmp_path)
    ed.build()
    ed.fig.canvas.draw()
    yield ed
    matplotlib.pyplot.close(ed.fig)


def _mouse(ed, kind, cell, button=MouseButton.LEFT):
    x, y = ed.ax.transData.transform(cell)
    ev = MouseEvent(kind, ed.fig.canvas, x, y, button=button)
    ed.fig.canvas.callbacks.process(kind, ev)


def _select_mode(ed, mode):
    ed.radio.set_active([m for m, _ in MODE_LABELS].index(mode))


def test_ui_click_toggles_obstacle(editor):
    _mouse(editor, "button_press_event", (0, 1))
    _mouse(editor, "button_release_event", (0, 1))
    assert (0, 1) in editor.state.obstacles
    _mouse(editor, "button_press_event", (0, 1))
    _mouse(editor, "button_release_event", (0, 1))
    assert (0, 1) not in editor.state.obstacles


def test_ui_drag_draws_wall_and_right_drag_erases(editor):
    _mouse(editor, "button_press_event", (0, 2))
    for y in (3, 4, 5, 6):
        _mouse(editor, "motion_notify_event", (0, y))
    _mouse(editor, "button_release_event", (0, 6))
    assert {(0, y) for y in range(2, 7)} <= editor.state.obstacles
    _mouse(editor, "button_press_event", (0, 2), MouseButton.RIGHT)
    _mouse(editor, "motion_notify_event", (0, 3), MouseButton.RIGHT)
    _mouse(editor, "button_release_event", (0, 3), MouseButton.RIGHT)
    assert (0, 2) not in editor.state.obstacles and (0, 3) not in editor.state.obstacles
    assert (0, 4) in editor.state.obstacles


def test_ui_move_start_goal_and_dynamic(editor):
    _select_mode(editor, "start")
    _mouse(editor, "button_press_event", (2, 0))
    assert editor.state.start == (2, 0)
    _select_mode(editor, "goal")
    _mouse(editor, "button_press_event", (15, 3))
    assert editor.state.goal == (15, 3)
    assert "15, 3" in editor._info.get_text() or "(15, 3)" in editor._info.get_text()
    _select_mode(editor, "dynamic")
    editor.step_box.set_val("7")
    _mouse(editor, "button_press_event", (3, 0))
    assert editor.state.dynamic[(3, 0)] == 7
    editor.step_box.set_val("abc")
    _mouse(editor, "button_press_event", (12, 0))
    assert (12, 0) not in editor.state.dynamic and "tam sayı" in editor.state.message


def test_ui_start_button_requires_route(editor):
    editor.state.clear()
    for y in range(20):
        editor.state.set_obstacle((10, y), True)  # tam duvar: rota yok
    editor.redraw()
    assert "ROTA YOK" in editor.ax.get_title()
    editor._on_start(None)
    assert not editor.started and "rota yok" in editor.state.message
    editor.state.set_obstacle((10, 5), False)
    editor._on_start(None)
    assert editor.started


def test_ui_buttons_save_reset(editor, tmp_path):
    editor._on_save(None)
    assert (tmp_path / "harita_kullanici.csv").exists()
    editor.state.clear()
    editor._on_reset(None)
    assert len(editor.state.obstacles) == 95


# ------------------------------------------------------------ komut satırı
def test_cli_no_editor_runs(tmp_path):
    import main

    code = main.main(["--no-editor", "--no-gif", "--quiet", "--out", str(tmp_path)])
    assert code == 0
    assert (tmp_path / "1_ilk_rota.png").exists() and (tmp_path / "telemetri_log.csv").exists()
    assert len(list(tmp_path.glob("2_yeniden_planlama_*.png"))) == 3


def test_cli_editor_needs_window(capsys):
    import main

    assert main.main([]) == 2  # Agg arka ucunda pencere açılamaz: anlaşılır hata, takılma yok
    assert "--no-editor" in capsys.readouterr().err
