"""Madde 03: adım adım simülasyon ve yeniden planlama."""

import json

import pytest

from conftest import ROOT
from ika.grid_map import GridMap, MapFormatError, load_map
from ika.simulator import ObstacleEvent, SimConfig, Simulator, heading_between, line_of_sight, load_events, visible
from ika.telemetry import Status, TelemetryPacket


def _assert_physical(sim):
    """Her MOVING karesinde araç tam bir komşu hücre ilerler, durma karelerinde yerinde kalır."""
    for prev, cur in zip(sim.frames, sim.frames[1:]):
        dx = abs(cur.position[0] - prev.position[0])
        dy = abs(cur.position[1] - prev.position[1])
        if cur.status in (Status.MOVING, Status.GOAL_REACHED):
            assert dx + dy == 1, f"adım {cur.step}: tek hücre ilerlemeli"
            assert cur.position not in sim.grid.obstacles
            assert cur.position not in cur.known_dynamic
        else:
            assert (dx, dy) == (0, 0) and cur.speed_mps == 0.0


def test_no_events_follows_initial_route():
    g = load_map(ROOT / "maps" / "harita_20x20.csv")
    sim = Simulator(g, g.start, g.goal).run()
    assert sim.success and not sim.replans
    assert list(sim.frames[-1].traveled) == sim.initial.path
    assert sim.frames[0].status == Status.IDLE
    assert len(sim.frames) == len(sim.initial.path)  # IDLE + her hücre için bir kare
    _assert_physical(sim)


def test_delivered_scenario():
    g = load_map(ROOT / "maps" / "harita_20x20.csv")
    events = load_events(ROOT / "maps" / "dinamik_engeller.json", g)
    sim = Simulator(g, g.start, g.goal, events).run()
    assert sim.success
    assert len(sim.replans) == 3
    _assert_physical(sim)
    # Her yeniden planlamadan önce: ENGEL_DURDU (hız 0) -> ROTA_HESAPLANIYOR
    statuses = [f.status for f in sim.frames]
    for rec in sim.replans:
        i = next(k for k, f in enumerate(sim.frames) if f.step == rec.step)
        assert statuses[i - 1] == Status.OBSTACLE_STOP and statuses[i] == Status.REPLANNING
        assert rec.blocking, "yeniden planlama yalnızca rota kesildiğinde yapılır"
    # Rota dışı engel (13, 3) görülür ama yeniden planlama tetiklemez
    seen_off_route = [f for f in sim.frames if "rota geçerli" in f.message]
    assert seen_off_route and "(13, 3)" in seen_off_route[0].message
    assert all(rec.step > seen_off_route[0].step for rec in sim.replans)
    # İş makinesinin (6, 11) hücresi duvarın arkasında kalır; araç köşeyi dönünce görür
    last = sim.replans[-1]
    assert last.blocking == ((6, 11),) and last.position == (6, 9)


def test_stop_then_replan_around_obstacle():
    g = GridMap(20, 20)
    # (0,0)->(19,0) düz koridor; adım 3'te (8,0)'da engel belirir
    sim = Simulator(g, (0, 0), (19, 0), [ObstacleEvent(3, ((8, 0),))], SimConfig(sensor_range=2)).run()
    assert sim.success and len(sim.replans) == 1
    stop = next(f for f in sim.frames if f.status == Status.OBSTACLE_STOP)
    assert stop.speed_mps == 0.0 and stop.position == (6, 0)  # engelden 2 hücre önce
    assert (8, 0) not in sim.frames[-1].traveled
    assert sim.distance_m == 21  # engelin etrafından dolanma +2


def test_obstacle_beyond_sensor_range_is_detected_later():
    g = GridMap(20, 20)
    sim = Simulator(g, (0, 0), (19, 0), [ObstacleEvent(1, ((15, 0),))], SimConfig(sensor_range=3)).run()
    stop = next(f for f in sim.frames if f.status == Status.OBSTACLE_STOP)
    assert stop.position == (12, 0)
    # Belirdiği andan algılanana kadar "henüz algılanmadı" olarak görünür
    assert (15, 0) in sim.frames[1].unseen_dynamic and (15, 0) not in sim.frames[1].known_dynamic


def test_no_path_after_obstacle_stops_safely():
    g = GridMap(20, 20, {(x, 10) for x in range(20) if x != 5})  # tek geçitli duvar
    sim = Simulator(g, (5, 0), (5, 19), [ObstacleEvent(2, ((5, 10),))]).run()
    assert sim.final_status == Status.NO_PATH
    assert sim.frames[-1].speed_mps == 0.0
    assert sim.replans[-1].new_path is None


def test_goal_blocked_dynamically_gives_no_path():
    g = GridMap(20, 20)
    sim = Simulator(g, (0, 0), (10, 0), [ObstacleEvent(2, ((10, 0),))]).run()
    assert sim.final_status == Status.NO_PATH


def test_event_on_vehicle_cell_is_ignored():
    g = GridMap(20, 20)
    # Araç adım 2 sonunda (2,0)'dadır; adım 3'te aynı hücreye engel konamaz.
    sim = Simulator(g, (0, 0), (5, 0), [ObstacleEvent(3, ((2, 0),))]).run()
    assert sim.frames[3].step == 3 and "yok sayıldı" in sim.frames[3].message
    assert sim.success and not sim.replans


def test_initial_no_path():
    g = GridMap(20, 20, {(10, y) for y in range(20)})
    sim = Simulator(g, (0, 0), (19, 0)).run()
    assert sim.final_status == Status.NO_PATH and len(sim.frames) == 1


def test_telemetry_matches_frames():
    g = load_map(ROOT / "maps" / "harita_20x20.csv")
    events = load_events(ROOT / "maps" / "dinamik_engeller.json", g)
    sim = Simulator(g, g.start, g.goal, events).run()
    assert len(sim.packets) == len(sim.frames)
    for f, p in zip(sim.frames, sim.packets):
        d = TelemetryPacket.decode(p.encode())
        assert d.seq == f.step and d.status == f.status
        assert (d.x_m, d.y_m) == (f.position[0] * g.cell_size_m, f.position[1] * g.cell_size_m)
    batt = [f.battery_pct for f in sim.frames]
    assert all(b2 <= b1 for b1, b2 in zip(batt, batt[1:])), "batarya artmamalı"


def test_heading_convention():
    assert heading_between((5, 5), (5, 4)) == 0.0  # kuzey
    assert heading_between((5, 5), (6, 5)) == 90.0  # doğu
    assert heading_between((5, 5), (5, 6)) == 180.0  # güney
    assert heading_between((5, 5), (4, 5)) == 270.0  # batı
    assert heading_between((5, 5), (6, 6)) == 135.0  # güneydoğu


def test_load_events_validation(tmp_path):
    g = GridMap(20, 20)
    p = tmp_path / "e.json"
    p.write_text(json.dumps({"events": [{"step": 0, "cells": [[1, 1]]}]}), encoding="utf-8")
    with pytest.raises(MapFormatError, match="step"):
        load_events(p, g)
    p.write_text(json.dumps({"events": [{"step": 2, "cells": [[30, 1]]}]}), encoding="utf-8")
    with pytest.raises(MapFormatError, match="harita dışında"):
        load_events(p, g)
    p.write_text(json.dumps({"olaylar": []}), encoding="utf-8")
    with pytest.raises(MapFormatError, match="events"):
        load_events(p, g)


def test_diagonal_mode_runs():
    g = load_map(ROOT / "maps" / "harita_20x20.csv")
    events = load_events(ROOT / "maps" / "dinamik_engeller.json", g)
    sim = Simulator(g, g.start, g.goal, events, SimConfig(diagonal=True)).run()
    assert sim.success
    for prev, cur in zip(sim.frames, sim.frames[1:]):
        if cur.status == Status.MOVING:
            assert max(abs(cur.position[0] - prev.position[0]), abs(cur.position[1] - prev.position[1])) == 1


def test_line_of_sight_and_range():
    wall = {(5, y) for y in range(0, 10)}
    assert not line_of_sight(wall, (3, 4), (7, 4))  # duvar arada
    assert line_of_sight(wall, (3, 4), (4, 4))
    assert line_of_sight(set(), (0, 0), (3, 3))
    assert not visible(set(), (0, 0), (3, 3), 3.0)  # Öklid 4.24 > 3
    assert visible(set(), (0, 0), (2, 2), 3.0)


def test_obstacle_behind_wall_is_seen_only_after_corner():
    # Araç (0,5)'ten doğuya gider; (4,6)'daki engelin önünde (3,6)... (1..3,6) duvar var.
    g = GridMap(20, 20, {(1, 6), (2, 6), (3, 6)})
    ev = [ObstacleEvent(1, ((4, 6),))]
    sim = Simulator(g, (0, 5), (4, 9), ev, SimConfig(sensor_range=3)).run()
    stop = next(f for f in sim.frames if f.status == Status.OBSTACLE_STOP)
    # (0,5) ve (1,5)'ten engel menzil dışında (4.1 ve 3.2 > 3); (2,5)'ten menzilde (2.2) ama
    # görüş hattı duvarın (3,6) hücresine çarpar. Araç engeli ancak (3,5)'e gelince görür.
    assert stop.blocking == ((4, 6),) and stop.position == (3, 5)
    assert all(f.status != Status.OBSTACLE_STOP for f in sim.frames[: sim.frames.index(stop)])
    assert sim.success


def test_live_injection_stops_and_replans():
    g = GridMap(20, 20)
    s = Simulator(g, (0, 0), (19, 0))
    gen = s.steps()
    frames = [next(gen) for _ in range(4)]  # adım 0..3, araç (3,0)
    assert frames[-1].position == (3, 0)
    step = s.inject_obstacle([(6, 0)])
    assert step == 4
    frames += list(gen)
    res = s.result(frames)
    assert res.success and len(res.replans) == 1
    stop = next(f for f in frames if f.status == Status.OBSTACLE_STOP)
    assert stop.blocking == ((6, 0),) and stop.speed_mps == 0.0
    replan = next(f for f in frames if f.status == Status.REPLANNING)
    assert replan.previous_path[0] == stop.position and (6, 0) in replan.previous_path
    assert (6, 0) not in replan.planned_path
