"""A* yol planlayıcı (Madde 02).

* 4 komşulukta sezgisel fonksiyon Manhattan uzaklığıdır.
* 8 komşulukta (``diagonal=True``) oktil uzaklık kullanılır.

İki sezgisel de *kabul edilebilir* (gerçek maliyeti asla aşmaz) ve *tutarlıdır*
(h(n) <= c(n, m) + h(m)). Bu nedenle kapalı küme kullanan A* her zaman en kısa
rotayı döndürür.

Eşitlik bozma: Öncelik sırası ``(f, h, dönüş, sayaç)`` şeklindedir. Aynı ``f``
değerinde hedefe daha yakın düğüm (küçük ``h``) ve yön değiştirmeyen hareket
öne alınır. Bu, rota uzunluğunu değiştirmez; yalnızca eşit uzunluktaki rotalar
arasında daha az zikzak yapanı seçtirir ve gereksiz düğüm açılımını azaltır.
"""

from __future__ import annotations

import heapq
import itertools
import math
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Optional

from .grid_map import SQRT2, Cell, GridMap


def manhattan(a: Cell, b: Cell) -> float:
    return float(abs(a[0] - b[0]) + abs(a[1] - b[1]))


def octile(a: Cell, b: Cell) -> float:
    dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
    return (dx + dy) + (SQRT2 - 2.0) * min(dx, dy)


@dataclass(frozen=True)
class SearchResult:
    """A* aramasının sonucu."""

    path: Optional[List[Cell]]  # başlangıç..hedef (ikisi de dahil); yoksa None
    cost: float  # rota uzunluğu (hücre); yol yoksa inf
    expanded: int  # açılan (kapalı kümeye alınan) düğüm sayısı
    explored: FrozenSet[Cell] = field(default_factory=frozenset)  # görselleştirme için

    @property
    def found(self) -> bool:
        return self.path is not None

    @property
    def turns(self) -> int:
        """Rotadaki yön değişikliği sayısı."""
        if not self.path or len(self.path) < 3:
            return 0
        count = 0
        prev = None
        for a, b in zip(self.path, self.path[1:]):
            d = (b[0] - a[0], b[1] - a[1])
            if prev is not None and d != prev:
                count += 1
            prev = d
        return count


def astar(grid: GridMap, start: Cell, goal: Cell, diagonal: bool = False) -> SearchResult:
    """``start`` hücresinden ``goal`` hücresine en kısa rotayı bulur.

    Başlangıç veya hedef harita dışındaysa ``ValueError`` fırlatır.
    Başlangıç/hedef engelliyse ya da yol yoksa ``found == False`` döner
    (dinamik engellerde hedef kapanabilir; bu bir hata değil, bir durumdur).
    """
    for name, c in (("Başlangıç", start), ("Hedef", goal)):
        if not grid.in_bounds(c):
            raise ValueError(f"{name} harita dışında: {c}")

    if not grid.is_free(start) or not grid.is_free(goal):
        return SearchResult(None, math.inf, 0)
    if start == goal:
        return SearchResult([start], 0.0, 1, frozenset({start}))

    h = octile if diagonal else manhattan
    tie = itertools.count()

    g: Dict[Cell, float] = {start: 0.0}
    came_from: Dict[Cell, Cell] = {}
    closed: set[Cell] = set()
    h0 = h(start, goal)
    open_heap = [(h0, h0, 0, next(tie), start)]

    while open_heap:
        _, _, _, _, cur = heapq.heappop(open_heap)
        if cur in closed:
            continue  # aynı düğümün eskimiş (daha pahalı) kaydı
        closed.add(cur)
        if cur == goal:
            path = [cur]
            while path[-1] in came_from:
                path.append(came_from[path[-1]])
            path.reverse()
            return SearchResult(path, g[goal], len(closed), frozenset(closed))

        parent = came_from.get(cur)
        in_dir = (cur[0] - parent[0], cur[1] - parent[1]) if parent else None
        for nb, step in grid.neighbors(cur, diagonal):
            if nb in closed:
                continue
            ng = g[cur] + step
            if ng < g.get(nb, math.inf) - 1e-9:
                g[nb] = ng
                came_from[nb] = cur
                hn = h(nb, goal)
                turn = 0 if in_dir is None or (nb[0] - cur[0], nb[1] - cur[1]) == in_dir else 1
                heapq.heappush(open_heap, (ng + hn, hn, turn, next(tie), nb))

    return SearchResult(None, math.inf, len(closed), frozenset(closed))


def dijkstra_cost(grid: GridMap, start: Cell, goal: Cell, diagonal: bool = False) -> float:
    """Referans çözüm: sezgiselsiz Dijkstra. Testlerde A* optimalliğini doğrular."""
    if not grid.is_free(start) or not grid.is_free(goal):
        return math.inf
    dist: Dict[Cell, float] = {start: 0.0}
    heap = [(0.0, start)]
    done: set[Cell] = set()
    while heap:
        d, cur = heapq.heappop(heap)
        if cur in done:
            continue
        if cur == goal:
            return d
        done.add(cur)
        for nb, step in grid.neighbors(cur, diagonal):
            nd = d + step
            if nd < dist.get(nb, math.inf):
                dist[nb] = nd
                heapq.heappush(heap, (nd, nb))
    return math.inf
