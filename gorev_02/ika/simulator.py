"""Adım adım hareket simülasyonu ve dinamik yeniden planlama (Madde 03).

Model
-----
* Zaman ayrıktır: her ``tick`` ``step_time_s`` saniyedir. Araç bir tick'te
  rotasındaki bir sonraki hücreye geçer.
* **Dünya** ile **aracın bildiği harita** ayrı tutulur. Dinamik engeller olay
  dosyasındaki adımda (ya da canlı modda kullanıcı tıkladığında) dünyada belirir.
  Araç bir engeli ancak sensörü onu *görebiliyorsa* öğrenir: engel en çok
  ``sensor_range`` hücre uzaktadır (Öklid) **ve** araçla engel arasındaki düz çizgiyi
  başka bir engel kesmez (görüş hattı). Duvarın arkasındaki engel görülmez.
* Rotanın kalan kısmında bilinen bir engel varsa araç durur (``OBSTACLE_STOP``,
  hız 0). Bir sonraki tick'te mevcut hücresinden A* ile yeni rota hesaplanır
  (``REPLANNING``). Yol yoksa araç ``NO_PATH`` durumunda güvenli şekilde bekler.
* Rotanın dışına düşen bir engel yeniden planlama tetiklemez. Engel eklemek hiçbir
  rotayı kısaltamayacağı için hâlâ geçerli olan rota en kısa olmaya devam eder.

Her tick bir ``Frame`` (anlık durum) ve bir telemetri paketi üretir.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, FrozenSet, Iterator, List, Optional, Sequence, Tuple

from .astar import SearchResult, astar
from .grid_map import Cell, GridMap, MapFormatError
from .telemetry import STATUS_TR, Status, TelemetryPacket


# ------------------------------------------------------------------- olaylar
@dataclass(frozen=True)
class ObstacleEvent:
    """``step`` adımında ``cells`` hücrelerinde yeni engel belirir."""

    step: int
    cells: Tuple[Cell, ...]
    note: str = ""


def load_events(path: str | Path, grid: GridMap) -> List[ObstacleEvent]:
    """Dinamik engel olaylarını JSON dosyasından okur.

    Biçim::

        {"events": [{"step": 6, "cells": [[9, 6]], "note": "Yola düşen kaya"}]}
    """
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise MapFormatError(f"{path.name}: geçersiz JSON ({exc.msg}, satır {exc.lineno}).") from exc
    raw = data.get("events") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        raise MapFormatError(f"{path.name}: kökte 'events' listesi olmalı.")

    events: List[ObstacleEvent] = []
    for i, ev in enumerate(raw):
        where = f"{path.name} events[{i}]"
        if not isinstance(ev, dict):
            raise MapFormatError(f"{where}: nesne olmalı.")
        step = ev.get("step")
        if not isinstance(step, int) or isinstance(step, bool) or step < 1:
            raise MapFormatError(f"{where}: 'step' 1 veya daha büyük bir tam sayı olmalı.")
        cells_raw = ev.get("cells")
        if not isinstance(cells_raw, list) or not cells_raw:
            raise MapFormatError(f"{where}: 'cells' boş olmayan bir liste olmalı.")
        cells = []
        for c in cells_raw:
            if not (
                isinstance(c, list)
                and len(c) == 2
                and all(isinstance(v, int) and not isinstance(v, bool) for v in c)
            ):
                raise MapFormatError(f"{where}: hücre [x, y] biçiminde olmalı, gelen: {c!r}")
            cell = (c[0], c[1])
            if not grid.in_bounds(cell):
                raise MapFormatError(f"{where}: hücre harita dışında: {cell}")
            cells.append(cell)
        events.append(ObstacleEvent(step, tuple(cells), str(ev.get("note", ""))))
    return sorted(events, key=lambda e: e.step)


# ------------------------------------------------------------------- yapılar
@dataclass(frozen=True)
class SimConfig:
    step_time_s: float = 1.0  # bir tick süresi
    sensor_range: float = 3.0  # hücre (Öklid menzil, görüş hattı ile)
    diagonal: bool = False
    battery_start_pct: float = 100.0
    battery_per_m: float = 0.5  # sürüşte metre başına tüketim (%)
    battery_idle_per_s: float = 0.05  # elektronik / bekleme tüketimi (%/s)
    max_steps: int = 5000  # sonsuz döngü koruması
    vehicle_id: int = 1

    def __post_init__(self) -> None:
        if self.step_time_s <= 0:
            raise ValueError("step_time_s pozitif olmalı.")
        if self.sensor_range < 1:
            raise ValueError("sensor_range en az 1 olmalı.")


@dataclass(frozen=True)
class Frame:
    """Bir tick sonundaki anlık durum."""

    step: int
    time_s: float
    position: Cell
    heading_deg: float
    speed_mps: float
    battery_pct: float
    status: Status
    planned_path: Tuple[Cell, ...]  # kalan rota (mevcut hücre dahil)
    traveled: Tuple[Cell, ...]
    known_dynamic: FrozenSet[Cell]  # aracın algıladığı dinamik engeller
    unseen_dynamic: FrozenSet[Cell]  # belirmiş ama henüz algılanmamış engeller
    message: str
    blocking: Tuple[Cell, ...] = ()  # rotayı kesen engeller (durma / yeniden planlama karesi)
    previous_path: Tuple[Cell, ...] = ()  # yeniden planlamadan önceki (kesilen) rota


@dataclass(frozen=True)
class ReplanRecord:
    step: int
    position: Cell
    blocking: Tuple[Cell, ...]
    old_path: Tuple[Cell, ...]
    new_path: Optional[Tuple[Cell, ...]]
    expanded: int


@dataclass
class SimulationResult:
    grid: GridMap  # statik harita
    start: Cell
    goal: Cell
    config: SimConfig
    initial: SearchResult
    frames: List[Frame] = field(default_factory=list)
    replans: List[ReplanRecord] = field(default_factory=list)
    packets: List[TelemetryPacket] = field(default_factory=list)

    @property
    def final_status(self) -> Status:
        return self.frames[-1].status

    @property
    def success(self) -> bool:
        return self.final_status == Status.GOAL_REACHED

    @property
    def distance_m(self) -> float:
        t = self.frames[-1].traveled
        return sum(math.dist(a, b) for a, b in zip(t, t[1:])) * self.grid.cell_size_m


def heading_between(a: Cell, b: Cell) -> float:
    """Pusula yönü (derece): 0 = kuzey (yukarı, -y), 90 = doğu (+x), saat yönünde."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    return math.degrees(math.atan2(dx, -dy)) % 360.0


def chebyshev(a: Cell, b: Cell) -> int:
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def line_of_sight(obstacles, a: Cell, b: Cell, samples_per_cell: int = 10) -> bool:
    """``a`` hücresinden ``b`` hücresine düz çizgi başka bir engele çarpmıyor mu?

    Çizgi hücre merkezleri arasında çekilir ve sık aralıklarla örneklenir; uç hücreler
    (araç ve hedeflenen engel) sayılmaz.
    """
    (x0, y0), (x1, y1) = a, b
    n = max(1, int(math.ceil(math.dist(a, b) * samples_per_cell)))
    for i in range(1, n):
        t = i / n
        c = (int(math.floor(x0 + (x1 - x0) * t + 0.5)), int(math.floor(y0 + (y1 - y0) * t + 0.5)))
        if c != a and c != b and c in obstacles:
            return False
    return True


def visible(obstacles, pos: Cell, c: Cell, sensor_range: float) -> bool:
    """Sensör ``pos``'tan ``c``'yi görür mü: menzil içinde ve görüş hattı açık."""
    return math.dist(pos, c) <= sensor_range + 1e-9 and line_of_sight(obstacles, pos, c)


# ------------------------------------------------------------------- simülatör
class Simulator:
    def __init__(
        self,
        grid: GridMap,
        start: Cell,
        goal: Cell,
        events: Sequence[ObstacleEvent] = (),
        config: SimConfig = SimConfig(),
    ) -> None:
        for name, c in (("Başlangıç", start), ("Hedef", goal)):
            if not grid.in_bounds(c):
                raise ValueError(f"{name} harita dışında: {c}")
        if start in grid.obstacles:
            raise ValueError(f"Başlangıç bir engelin üzerinde: {start}")
        self.static = grid.copy()
        self.start = start
        self.goal = goal
        self.events = sorted(events, key=lambda e: e.step)
        self.cfg = config
        self._events_by_step: Dict[int, List[ObstacleEvent]] = defaultdict(list)
        for ev in self.events:
            self._events_by_step[ev.step].append(ev)
        self._current_step = 0
        self._initial: Optional[SearchResult] = None
        self._replans: List[ReplanRecord] = []

    @property
    def current_step(self) -> int:
        return self._current_step

    def inject_obstacle(self, cells: Sequence[Cell], note: str = "canlı eklendi") -> int:
        """Çalışan simülasyona yeni engel ekler; engel bir sonraki adımda belirir.

        Dönüş: engelin belireceği adım numarası.
        """
        cells = tuple(c for c in cells if self.static.in_bounds(c))
        if not cells:
            raise ValueError("Harita dışında hücre.")
        step = self._current_step + 1
        ev = ObstacleEvent(step, cells, note)
        self.events.append(ev)
        self._events_by_step[step].append(ev)
        return step

    def run(self) -> SimulationResult:
        return self.result(list(self.steps()))

    def result(self, frames: Sequence[Frame]) -> SimulationResult:
        """Üretilmiş karelerden sonuç nesnesi (telemetri paketleri dahil) kurar."""
        frames = list(frames)
        res = SimulationResult(
            self.static, self.start, self.goal, self.cfg, self._initial, frames, list(self._replans)
        )
        cs = self.static.cell_size_m
        res.packets = [
            TelemetryPacket(
                seq=f.step,
                timestamp_ms=int(round(f.time_s * 1000)),
                x_m=f.position[0] * cs,
                y_m=f.position[1] * cs,
                heading_deg=f.heading_deg,
                speed_mps=f.speed_mps,
                battery_pct=f.battery_pct,
                status=f.status,
                vehicle_id=self.cfg.vehicle_id,
            )
            for f in frames
        ]
        return res

    def steps(self) -> Iterator[Frame]:
        """Simülasyonu tick tick üretir (canlı animasyon için de kullanılır)."""
        cfg = self.cfg
        cs = self.static.cell_size_m
        world = self.static.copy()  # gerçek dünya
        known = self.static.copy()  # aracın bildiği harita
        events = self._events_by_step  # canlı modda sonradan eklenenler de burada

        dynamic_world: set[Cell] = set()
        known_dynamic: set[Cell] = set()
        self._replans: List[ReplanRecord] = []

        pos = self.start
        heading = 0.0
        battery = cfg.battery_start_pct
        traveled: List[Cell] = [pos]
        step = 0
        self._current_step = 0

        def frame(status: Status, speed: float, path: Sequence[Cell], msg: str,
                  blocking: Sequence[Cell] = (), previous: Sequence[Cell] = ()) -> Frame:
            return Frame(
                step=step,
                time_s=step * cfg.step_time_s,
                position=pos,
                heading_deg=heading,
                speed_mps=speed,
                battery_pct=round(battery, 3),
                status=status,
                planned_path=tuple(path),
                traveled=tuple(traveled),
                known_dynamic=frozenset(known_dynamic),
                unseen_dynamic=frozenset(dynamic_world - known_dynamic),
                message=msg,
                blocking=tuple(blocking),
                previous_path=tuple(previous),
            )

        # --- Adım 0: ilk planlama
        first = astar(known, pos, self.goal, cfg.diagonal)
        self._initial = first
        if not first.found:
            yield frame(Status.NO_PATH, 0.0, (), "İlk rota bulunamadı; araç beklemede.")
            return
        path: List[Cell] = list(first.path or [])
        idx = 0  # path[idx] == pos
        yield frame(
            Status.IDLE,
            0.0,
            path,
            f"İlk rota hesaplandı: {len(path) - 1} adım, {first.expanded} düğüm açıldı.",
        )
        if pos == self.goal:
            yield frame(Status.GOAL_REACHED, 0.0, path, "Araç zaten hedefte.")
            return

        state = Status.MOVING
        while True:
            step += 1
            self._current_step = step
            if step > cfg.max_steps:
                yield frame(Status.FAULT, 0.0, path[idx:], "Adım sınırı aşıldı; görev iptal.")
                return
            notes: List[str] = []

            # 1) Dünyada yeni engeller belirir
            for ev in events.get(step, ()):
                for c in ev.cells:
                    if c == pos:
                        notes.append(f"{c} aracın bulunduğu hücre; olay yok sayıldı.")
                    elif c not in world.obstacles:
                        world.add_obstacle(c)
                        dynamic_world.add(c)
                        notes.append(f"Dünyada yeni engel: {c}" + (f" ({ev.note})" if ev.note else ""))

            # 2) Sensör: menzilde ve görüş hattında olan yeni engeller öğrenilir
            sensed = sorted(
                (c for c in dynamic_world - known_dynamic
                 if visible(world.obstacles, pos, c, cfg.sensor_range)),
                key=lambda c: (c[1], c[0]),
            )
            for c in sensed:
                known.add_obstacle(c)
                known_dynamic.add(c)
            remaining = path[idx + 1 :]
            blocking = tuple(c for c in remaining if c in known.obstacles)
            if sensed:
                listed = ", ".join(map(str, sensed))
                if blocking:
                    notes.append(f"Sensör engel algıladı: {listed}.")
                else:
                    notes.append(f"Sensör rota dışında engel algıladı: {listed}; rota geçerli, yeniden planlama gerekmiyor.")

            dt = cfg.step_time_s

            # 3) Rota kesildiyse dur
            if blocking and state in (Status.MOVING, Status.REPLANNING):
                state = Status.OBSTACLE_STOP
                battery -= cfg.battery_idle_per_s * dt
                notes.append(f"Rota üzerinde engel: {', '.join(map(str, blocking))} -> ARAÇ DURDU.")
                yield frame(Status.OBSTACLE_STOP, 0.0, path[idx:], " ".join(notes), blocking=blocking)
                continue

            # 4) Durduysa yeniden planla
            if state == Status.OBSTACLE_STOP:
                battery -= cfg.battery_idle_per_s * dt
                old = tuple(path[idx:])
                cut = tuple(c for c in old if c in known.obstacles)
                res = astar(known, pos, self.goal, cfg.diagonal)
                self._replans.append(
                    ReplanRecord(step, pos, cut, old, tuple(res.path) if res.path else None, res.expanded)
                )
                if not res.found:
                    notes.append("Hedefe rota kalmadı -> araç güvenli durumda bekliyor.")
                    yield frame(Status.NO_PATH, 0.0, (), " ".join(notes), blocking=cut, previous=old)
                    return
                path, idx = list(res.path or []), 0
                state = Status.REPLANNING
                notes.append(
                    f"Yeni rota: {len(path) - 1} adım ({res.expanded} düğüm açıldı)."
                )
                yield frame(Status.REPLANNING, 0.0, path, " ".join(notes), blocking=cut, previous=old)
                continue

            # 5) Bir hücre ilerle
            state = Status.MOVING
            nxt = path[idx + 1]
            heading = heading_between(pos, nxt)
            dist_m = math.dist(pos, nxt) * cs
            speed = dist_m / dt
            battery -= cfg.battery_per_m * dist_m + cfg.battery_idle_per_s * dt
            prev = pos
            pos, idx = nxt, idx + 1
            traveled.append(pos)

            if battery <= 0:
                battery = 0.0
                notes.append("Batarya bitti -> araç durdu.")
                yield frame(Status.FAULT, 0.0, path[idx:], " ".join(notes))
                return
            if pos == self.goal:
                notes.append(f"{prev} -> {pos}. HEDEFE ULAŞILDI.")
                yield frame(Status.GOAL_REACHED, 0.0, path[idx:], " ".join(notes))
                return
            notes.insert(0, f"{prev} -> {pos}")
            yield frame(Status.MOVING, speed, path[idx:], " ".join(notes))


def format_frame(f: Frame) -> str:
    """Konsol için tek satırlık adım özeti."""
    return (
        f"[Adım {f.step:3d} | t={f.time_s:6.1f} s] {STATUS_TR[f.status]:<18} "
        f"konum=({f.position[0]:2d},{f.position[1]:2d}) yön={f.heading_deg:6.1f}° "
        f"hız={f.speed_mps:4.2f} m/s batarya=%{f.battery_pct:5.1f} | {f.message}"
    )
