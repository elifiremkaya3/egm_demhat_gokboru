"""Izgara harita modeli ve CSV / JSON yükleyicileri (Madde 01).

Koordinat sistemi
-----------------
Bir hücre ``(x, y)`` demetiyle gösterilir:

* ``x`` = sütun indeksi, soldan sağa (doğu yönü),
* ``y`` = satır indeksi, yukarıdan aşağıya (güney yönü).

CSV dosyasında satır numarası ``y``, sütun numarası ``x`` olur. Böylece dosya
ekrandaki çizimle birebir aynı görünür.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator, List, Optional, Set, Tuple

Cell = Tuple[int, int]

MIN_SIZE = 20  # Şartname: en az 20x20 hücre

FREE = "0"
OBSTACLE = "1"
START = "S"
GOAL = "G"

# 4 komşuluk: K, D, G, B (sabit sıra -> deterministik sonuç)
DIRS_4: Tuple[Cell, ...] = ((0, -1), (1, 0), (0, 1), (-1, 0))
# Çaprazlar: KD, GD, GB, KB
DIRS_DIAG: Tuple[Cell, ...] = ((1, -1), (1, 1), (-1, 1), (-1, -1))

SQRT2 = math.sqrt(2.0)


class MapFormatError(ValueError):
    """Harita dosyası veya harita parametreleri geçersiz olduğunda fırlatılır."""


@dataclass
class GridMap:
    """Engelli ızgara harita.

    ``obstacles`` kümesi engelli hücreleri tutar; geri kalan her hücre serbesttir.
    """

    width: int
    height: int
    obstacles: Set[Cell] = field(default_factory=set)
    start: Optional[Cell] = None
    goal: Optional[Cell] = None
    cell_size_m: float = 1.0

    def __post_init__(self) -> None:
        if not (isinstance(self.width, int) and isinstance(self.height, int)):
            raise MapFormatError("Genişlik ve yükseklik tam sayı olmalı.")
        if self.width < 1 or self.height < 1:
            raise MapFormatError("Genişlik ve yükseklik en az 1 olmalı.")
        if not (isinstance(self.cell_size_m, (int, float)) and self.cell_size_m > 0):
            raise MapFormatError("cell_size_m pozitif bir sayı olmalı.")
        self.obstacles = {tuple(c) for c in self.obstacles}  # type: ignore[misc]
        for c in self.obstacles:
            if not self.in_bounds(c):
                raise MapFormatError(f"Engel harita dışında: {c}")
        for name, c in (("Başlangıç", self.start), ("Hedef", self.goal)):
            if c is None:
                continue
            if not self.in_bounds(c):
                raise MapFormatError(f"{name} harita dışında: {c}")
            if c in self.obstacles:
                raise MapFormatError(f"{name} bir engelin üzerinde: {c}")

    # ------------------------------------------------------------------ sorgular
    def in_bounds(self, c: Cell) -> bool:
        x, y = c
        return 0 <= x < self.width and 0 <= y < self.height

    def is_free(self, c: Cell) -> bool:
        return self.in_bounds(c) and c not in self.obstacles

    def neighbors(self, c: Cell, diagonal: bool = False) -> Iterator[Tuple[Cell, float]]:
        """Serbest komşuları ``(hücre, adım_maliyeti)`` olarak üretir.

        Çapraz harekette köşe kesme yasaktır: iki dik komşudan biri engelse
        araç gövdesi engelin köşesine sürtüneceği için çapraz geçiş yapılmaz.
        """
        x, y = c
        for dx, dy in DIRS_4:
            n = (x + dx, y + dy)
            if self.is_free(n):
                yield n, 1.0
        if diagonal:
            for dx, dy in DIRS_DIAG:
                n = (x + dx, y + dy)
                if (
                    self.is_free(n)
                    and self.is_free((x + dx, y))
                    and self.is_free((x, y + dy))
                ):
                    yield n, SQRT2

    def add_obstacle(self, c: Cell) -> None:
        if not self.in_bounds(c):
            raise MapFormatError(f"Engel harita dışında: {c}")
        self.obstacles.add(c)

    def copy(self) -> "GridMap":
        return GridMap(
            self.width,
            self.height,
            set(self.obstacles),
            self.start,
            self.goal,
            self.cell_size_m,
        )

    def to_matrix(self) -> List[List[int]]:
        """0 = serbest, 1 = engel olan satır listesi (``m[y][x]``)."""
        return [
            [1 if (x, y) in self.obstacles else 0 for x in range(self.width)]
            for y in range(self.height)
        ]

    @property
    def obstacle_ratio(self) -> float:
        return len(self.obstacles) / (self.width * self.height)


# ---------------------------------------------------------------------- yükleme
_SPLIT = re.compile(r"[;,\s]+")


def _check_size(width: int, height: int, min_size: int, source: str) -> None:
    if width < min_size or height < min_size:
        raise MapFormatError(
            f"{source}: harita {width}x{height}; şartname en az "
            f"{min_size}x{min_size} istiyor."
        )


def load_csv(path: str | Path, min_size: int = MIN_SIZE, cell_size_m: float = 1.0) -> GridMap:
    """CSV ızgara haritasını okur.

    Biçim: her satır haritanın bir satırıdır; hücreler ``,`` ``;`` veya boşlukla
    ayrılır. ``0`` serbest, ``1`` engel, ``S`` başlangıç, ``G`` hedef.
    ``#`` ile başlayan satırlar yorumdur.
    """
    path = Path(path)
    text = path.read_text(encoding="utf-8-sig")  # Excel BOM'unu temizler
    rows: List[List[str]] = []
    line_numbers: List[int] = []
    for lineno, raw in enumerate(io.StringIO(text), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        tokens = [t.upper() for t in _SPLIT.split(line) if t]
        rows.append(tokens)
        line_numbers.append(lineno)

    if not rows:
        raise MapFormatError(f"{path.name}: dosyada harita satırı yok.")

    width = len(rows[0])
    obstacles: Set[Cell] = set()
    start: Optional[Cell] = None
    goal: Optional[Cell] = None
    for y, (tokens, lineno) in enumerate(zip(rows, line_numbers)):
        if len(tokens) != width:
            raise MapFormatError(
                f"{path.name} satır {lineno}: {len(tokens)} hücre var, "
                f"ilk satırda {width} vardı (harita dikdörtgen olmalı)."
            )
        for x, tok in enumerate(tokens):
            if tok == FREE:
                continue
            if tok == OBSTACLE:
                obstacles.add((x, y))
            elif tok == START:
                if start is not None:
                    raise MapFormatError(f"{path.name} satır {lineno}: birden fazla 'S' var.")
                start = (x, y)
            elif tok == GOAL:
                if goal is not None:
                    raise MapFormatError(f"{path.name} satır {lineno}: birden fazla 'G' var.")
                goal = (x, y)
            else:
                raise MapFormatError(
                    f"{path.name} satır {lineno}, sütun {x}: geçersiz değer '{tok}' "
                    "(izin verilen: 0, 1, S, G)."
                )

    height = len(rows)
    _check_size(width, height, min_size, path.name)
    return GridMap(width, height, obstacles, start, goal, cell_size_m)


def _parse_cell(value: object, what: str, source: str) -> Cell:
    if (
        isinstance(value, (list, tuple))
        and len(value) == 2
        and all(isinstance(v, int) and not isinstance(v, bool) for v in value)
    ):
        return int(value[0]), int(value[1])
    raise MapFormatError(f"{source}: {what} [x, y] biçiminde iki tam sayı olmalı, gelen: {value!r}")


def load_json(path: str | Path, min_size: int = MIN_SIZE) -> GridMap:
    """JSON haritasını okur.

    Biçim::

        {
          "width": 20, "height": 20, "cell_size_m": 1.0,
          "start": [0, 0], "goal": [19, 19],
          "obstacles": [[4, 0], [4, 1], ...]
        }
    """
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise MapFormatError(f"{path.name}: geçersiz JSON ({exc.msg}, satır {exc.lineno}).") from exc
    if not isinstance(data, dict):
        raise MapFormatError(f"{path.name}: kök öğe bir JSON nesnesi olmalı.")

    for key in ("width", "height", "obstacles"):
        if key not in data:
            raise MapFormatError(f"{path.name}: '{key}' alanı eksik.")
    width, height = data["width"], data["height"]
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in (width, height)):
        raise MapFormatError(f"{path.name}: width ve height tam sayı olmalı.")
    _check_size(width, height, min_size, path.name)

    if not isinstance(data["obstacles"], list):
        raise MapFormatError(f"{path.name}: 'obstacles' bir liste olmalı.")
    obstacles = {
        _parse_cell(c, f"obstacles[{i}]", path.name) for i, c in enumerate(data["obstacles"])
    }
    start = _parse_cell(data["start"], "start", path.name) if data.get("start") is not None else None
    goal = _parse_cell(data["goal"], "goal", path.name) if data.get("goal") is not None else None
    cell_size = data.get("cell_size_m", 1.0)
    try:
        return GridMap(width, height, obstacles, start, goal, float(cell_size))
    except (TypeError, ValueError) as exc:
        raise MapFormatError(f"{path.name}: {exc}") from exc


def load_map(path: str | Path, min_size: int = MIN_SIZE) -> GridMap:
    """Uzantıya göre CSV veya JSON yükleyicisini seçer."""
    suffix = Path(path).suffix.lower()
    if suffix == ".csv":
        return load_csv(path, min_size=min_size)
    if suffix == ".json":
        return load_json(path, min_size=min_size)
    raise MapFormatError(f"Desteklenmeyen harita uzantısı: '{suffix}' (.csv veya .json olmalı).")


def save_csv(grid: GridMap, path: str | Path, header: str = "") -> None:
    """Haritayı CSV olarak yazar (S ve G işaretleriyle)."""
    out = io.StringIO()
    if header:
        for line in header.splitlines():
            out.write(f"# {line}\n")
    writer = csv.writer(out, lineterminator="\n")
    for y in range(grid.height):
        row = []
        for x in range(grid.width):
            c = (x, y)
            if c == grid.start:
                row.append(START)
            elif c == grid.goal:
                row.append(GOAL)
            else:
                row.append(OBSTACLE if c in grid.obstacles else FREE)
        writer.writerow(row)
    Path(path).write_text(out.getvalue(), encoding="utf-8")


def save_json(grid: GridMap, path: str | Path, description: str = "") -> None:
    """Haritayı JSON olarak yazar. Engeller (y, x) sırasına göre dizilir."""
    obstacles = sorted(grid.obstacles, key=lambda c: (c[1], c[0]))
    lines = ",\n    ".join(json.dumps(list(c)) for c in obstacles)
    head = {
        "description": description,
        "width": grid.width,
        "height": grid.height,
        "cell_size_m": grid.cell_size_m,
        "start": list(grid.start) if grid.start else None,
        "goal": list(grid.goal) if grid.goal else None,
    }
    body = ",\n  ".join(f"{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in head.items())
    text = "{\n  " + body + ',\n  "obstacles": [\n    ' + lines + "\n  ]\n}\n"
    Path(path).write_text(text, encoding="utf-8")
