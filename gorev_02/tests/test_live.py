"""Canlı simülasyon penceresi: tıklayarak engel ekleme, belirgin durma, duraklatma."""

import matplotlib

matplotlib.use("Agg", force=True)

import pytest  # noqa: E402
from matplotlib.backend_bases import MouseButton, MouseEvent  # noqa: E402

from ika.grid_map import GridMap  # noqa: E402
from ika.live import LiveSimulation  # noqa: E402
from ika.simulator import Simulator  # noqa: E402
from ika.telemetry import Status  # noqa: E402


@pytest.fixture
def live():
    g = GridMap(20, 20, {(10, y) for y in range(3, 20)})  # sağda bir duvar, üstte geçit
    lv = LiveSimulation(Simulator(g, (0, 0), (19, 0)), quiet=True)
    lv.build()
    lv.fig.canvas.draw()
    yield lv
    matplotlib.pyplot.close(lv.fig)


def _click(lv, cell, button=MouseButton.LEFT):
    x, y = lv.ax.transData.transform(cell)
    ev = MouseEvent("button_press_event", lv.fig.canvas, x, y, button=button)
    lv.fig.canvas.callbacks.process("button_press_event", ev)


def _run_until(lv, pred, limit=200):
    for _ in range(limit):
        if pred() or lv.finished:
            return
        lv._tick()


def test_first_frame_shown_before_start(live):
    assert len(live.frames) == 1 and live.frames[0].status == Status.IDLE
    assert "Adım 0" in live.ax.get_title()


def test_click_adds_obstacle_vehicle_stops_and_replans(live):
    _run_until(live, lambda: live.frames[-1].position == (3, 0))
    _click(live, (7, 0))  # aracın 4 hücre önüne, rotanın üstüne
    assert (7, 0) in live.pending and "belirecek" in live.message
    _run_until(live, lambda: live.frames[-1].status == Status.OBSTACLE_STOP)
    stop = live.frames[-1]
    assert stop.status == Status.OBSTACLE_STOP and stop.speed_mps == 0.0
    assert stop.blocking == ((7, 0),)
    texts = [t.get_text() for t in live.ax.texts]
    assert "ENGEL ALGILANDI — ARAÇ DURDU" in texts  # büyük kırmızı bant
    assert live.timer.interval == live.hold_ms  # durma karesi ekranda uzun kalır
    live._tick()
    replan = live.frames[-1]
    assert replan.status == Status.REPLANNING and (7, 0) in replan.previous_path
    assert "ROTA YENİDEN HESAPLANIYOR" in [t.get_text() for t in live.ax.texts]
    _run_until(live, lambda: False)
    res = live.result()
    assert res.success and len(res.replans) == 1 and (7, 0) not in res.frames[-1].traveled


def test_click_rejections(live):
    _click(live, live.frames[-1].position)
    assert "Aracın bulunduğu" in live.message
    _click(live, (10, 5))  # statik engel
    assert "zaten engel" in live.message
    _click(live, (19, 0), MouseButton.RIGHT)  # sağ tık yok sayılır
    assert (19, 0) not in live.pending


def test_pause_stops_advancing(live):
    live._toggle_pause(None)
    n = len(live.frames)
    for _ in range(5):
        live._tick()
    assert len(live.frames) == n and "DURAKLATILDI" in live._msg.get_text()
    live._toggle_pause(None)
    live._tick()
    assert len(live.frames) == n + 1


def test_no_path_after_live_obstacle(live):
    # Geçidi (10,0..2) tamamen kapat: hedefe rota kalmaz, araç güvenli bekler
    _run_until(live, lambda: live.frames[-1].position == (2, 0))
    for y in range(3):
        _click(live, (10, y))
    _run_until(live, lambda: False)
    assert live.frames[-1].status == Status.NO_PATH and live.finished
    assert "ROTA YOK — ARAÇ GÜVENLİ BEKLİYOR" in [t.get_text() for t in live.ax.texts]
