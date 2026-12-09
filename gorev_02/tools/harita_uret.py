"""Teslim haritasını tek bir kaynaktan CSV ve JSON olarak üretir.

İki dosyanın birebir aynı haritayı tanımlaması bu sayede garanti edilir
(ayrıca tests/test_grid_map.py bunu doğrular).

Kullanım:  python tools/harita_uret.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ika.grid_map import GridMap, save_csv, save_json  # noqa: E402

# '.' serbest, '#' engel, 'S' başlangıç, 'G' hedef
ASCII_MAP = """
S...................
....######..........
.........#...####...
..##.....#......#...
..##.....#......#...
..##..####......#...
................#...
#######.....#####...
............#.......
....#.......#..###..
....#..###..#...#...
....#..###......#...
....#.......#####...
....####............
..........######..##
.###......#.........
.#........#..####...
.#..####..#.....#...
..........#.....#...
......#.........#..G
"""


def parse(ascii_map: str) -> GridMap:
    rows = [r for r in ascii_map.strip("\n").splitlines()]
    height, width = len(rows), len(rows[0])
    obstacles, start, goal = set(), None, None
    for y, row in enumerate(rows):
        assert len(row) == width, f"satır {y} uzunluğu {len(row)} != {width}"
        for x, ch in enumerate(row):
            if ch == "#":
                obstacles.add((x, y))
            elif ch == "S":
                start = (x, y)
            elif ch == "G":
                goal = (x, y)
            else:
                assert ch == ".", f"geçersiz karakter {ch!r}"
    return GridMap(width, height, obstacles, start, goal, cell_size_m=1.0)


def main() -> None:
    grid = parse(ASCII_MAP)
    maps = ROOT / "maps"
    maps.mkdir(exist_ok=True)
    save_csv(
        grid,
        maps / "harita_20x20.csv",
        header=(
            "IKA gorev haritasi 20x20 - 0: serbest, 1: engel, S: baslangic, G: hedef\n"
            "Satir = y (yukaridan asagi), sutun = x (soldan saga). Hucre boyu 1 m."
        ),
    )
    save_json(grid, maps / "harita_20x20.json", description="İKA görev haritası 20x20 (CSV ile birebir aynı)")
    print(f"{grid.width}x{grid.height}, {len(grid.obstacles)} engel (%{100 * grid.obstacle_ratio:.1f}), "
          f"S={grid.start}, G={grid.goal}")


if __name__ == "__main__":
    main()
