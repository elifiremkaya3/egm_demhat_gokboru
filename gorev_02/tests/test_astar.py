"""Madde 02: A* doğruluğu ve optimalliği."""

import math
import random

import pytest

from conftest import ROOT
from ika.astar import astar, dijkstra_cost, manhattan, octile
from ika.grid_map import GridMap, load_map


def _valid_path(grid, path, start, goal, diagonal):
    assert path[0] == start and path[-1] == goal
    for a, b in zip(path, path[1:]):
        assert grid.is_free(a) and grid.is_free(b)
        assert b in {n for n, _ in grid.neighbors(a, diagonal)}, f"geçersiz adım {a}->{b}"
    assert len(set(path)) == len(path), "rota kendini tekrar ediyor"


def _path_cost(path):
    return sum(math.dist(a, b) for a, b in zip(path, path[1:]))


def test_delivered_map_route_is_optimal():
    g = load_map(ROOT / "maps" / "harita_20x20.csv")
    r = astar(g, g.start, g.goal)
    assert r.found
    _valid_path(g, r.path, g.start, g.goal, False)
    assert r.cost == dijkstra_cost(g, g.start, g.goal) == 38
    # 38 = Manhattan alt sınırı -> bu rota kanıtlanmış en kısa rotadır
    assert r.cost == manhattan(g.start, g.goal)


@pytest.mark.parametrize("diagonal", [False, True])
def test_astar_matches_dijkstra_on_random_maps(diagonal):
    rng = random.Random(2026)
    checked = found = 0
    for _ in range(300):
        w, h = rng.randint(20, 30), rng.randint(20, 30)
        density = rng.uniform(0.1, 0.4)
        obstacles = {(x, y) for x in range(w) for y in range(h) if rng.random() < density}
        start, goal = (rng.randrange(w), rng.randrange(h)), (rng.randrange(w), rng.randrange(h))
        obstacles -= {start, goal}
        g = GridMap(w, h, obstacles)
        r = astar(g, start, goal, diagonal)
        ref = dijkstra_cost(g, start, goal, diagonal)
        checked += 1
        if math.isinf(ref):
            assert not r.found and r.path is None
            continue
        found += 1
        assert r.found
        assert r.cost == pytest.approx(ref, abs=1e-9)
        assert _path_cost(r.path) == pytest.approx(ref, abs=1e-9)
        _valid_path(g, r.path, start, goal, diagonal)
    assert checked == 300 and found > 100  # testin anlamlı olduğundan emin ol


def test_unreachable_goal_returns_not_found():
    g = GridMap(20, 20, {(10, y) for y in range(20)})  # tam duvar
    r = astar(g, (0, 0), (19, 19))
    assert not r.found and r.path is None and math.isinf(r.cost)


def test_blocked_goal_returns_not_found():
    g = GridMap(20, 20, {(19, 19)})
    assert not astar(g, (0, 0), (19, 19)).found


def test_start_equals_goal():
    g = GridMap(20, 20)
    r = astar(g, (4, 4), (4, 4))
    assert r.path == [(4, 4)] and r.cost == 0


def test_out_of_bounds_raises():
    with pytest.raises(ValueError):
        astar(GridMap(20, 20), (0, 0), (20, 0))


def test_open_field_straight_line_and_few_turns():
    g = GridMap(20, 20)
    r = astar(g, (0, 0), (19, 19))
    assert r.cost == 38
    assert r.turns <= 2, "eşit uzunluktaki rotalar arasında az dönüşlü olan seçilmeli"


def test_heuristics_admissible():
    rng = random.Random(1)
    for _ in range(500):
        a = (rng.randrange(30), rng.randrange(30))
        b = (rng.randrange(30), rng.randrange(30))
        # Engelsiz harita: gerçek maliyet = sezgisel (sıkı alt sınır)
        assert manhattan(a, b) == abs(a[0] - b[0]) + abs(a[1] - b[1])
        assert octile(a, b) <= manhattan(a, b) + 1e-12


def test_astar_is_deterministic():
    g = load_map(ROOT / "maps" / "harita_20x20.csv")
    assert astar(g, g.start, g.goal).path == astar(g, g.start, g.goal).path
