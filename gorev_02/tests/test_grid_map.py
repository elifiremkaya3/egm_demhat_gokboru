"""Madde 01: harita modeli ve CSV/JSON yükleyicileri."""

import json

import pytest

from conftest import ROOT
from ika.grid_map import GridMap, MapFormatError, load_csv, load_json, load_map

MAPS = ROOT / "maps"


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def _csv_rows(n, fill="0"):
    return [[fill] * n for _ in range(n)]


def _rows_to_csv(rows, sep=","):
    return "\n".join(sep.join(r) for r in rows) + "\n"


# ------------------------------------------------------------ teslim haritası
def test_delivered_map_meets_spec():
    g = load_map(MAPS / "harita_20x20.csv")
    assert g.width >= 20 and g.height >= 20
    assert g.start == (0, 0) and g.goal == (19, 19)
    assert len(g.obstacles) > 0


def test_csv_and_json_describe_identical_map():
    a = load_map(MAPS / "harita_20x20.csv")
    b = load_map(MAPS / "harita_20x20.json")
    assert (a.width, a.height, a.start, a.goal) == (b.width, b.height, b.start, b.goal)
    assert a.obstacles == b.obstacles


# ------------------------------------------------------------ CSV
def test_csv_parses_obstacles_start_goal(tmp_path):
    rows = _csv_rows(20)
    rows[0][0], rows[19][19] = "S", "G"
    rows[3][7] = "1"  # y=3, x=7
    g = load_csv(_write(tmp_path, "m.csv", "# yorum satırı\n" + _rows_to_csv(rows)))
    assert g.obstacles == {(7, 3)}
    assert g.start == (0, 0) and g.goal == (19, 19)


@pytest.mark.parametrize("sep", [",", ";", " "])
def test_csv_accepts_comma_semicolon_space(tmp_path, sep):
    rows = _csv_rows(20)
    rows[5][2] = "1"
    g = load_csv(_write(tmp_path, "m.csv", _rows_to_csv(rows, sep)))
    assert g.obstacles == {(2, 5)}


def test_csv_with_excel_bom(tmp_path):
    p = tmp_path / "m.csv"
    p.write_bytes("﻿".encode("utf-8") + _rows_to_csv(_csv_rows(20)).encode("utf-8"))
    assert load_csv(p).width == 20


def test_csv_rejects_smaller_than_20x20(tmp_path):
    with pytest.raises(MapFormatError, match="en az 20x20"):
        load_csv(_write(tmp_path, "m.csv", _rows_to_csv(_csv_rows(19))))


def test_csv_rejects_ragged_rows_with_line_number(tmp_path):
    rows = _csv_rows(20)
    rows[4] = rows[4][:-1]
    with pytest.raises(MapFormatError, match="satır 5"):
        load_csv(_write(tmp_path, "m.csv", _rows_to_csv(rows)))


def test_csv_rejects_invalid_token(tmp_path):
    rows = _csv_rows(20)
    rows[2][3] = "x"
    with pytest.raises(MapFormatError, match="geçersiz değer"):
        load_csv(_write(tmp_path, "m.csv", _rows_to_csv(rows)))


def test_csv_rejects_duplicate_start(tmp_path):
    rows = _csv_rows(20)
    rows[0][0] = rows[1][1] = "S"
    with pytest.raises(MapFormatError, match="birden fazla 'S'"):
        load_csv(_write(tmp_path, "m.csv", _rows_to_csv(rows)))


def test_csv_rejects_empty_file(tmp_path):
    with pytest.raises(MapFormatError):
        load_csv(_write(tmp_path, "m.csv", "# sadece yorum\n\n"))


# ------------------------------------------------------------ JSON
def _json_map(**over):
    d = {"width": 20, "height": 20, "start": [0, 0], "goal": [19, 19], "obstacles": [[5, 5], [6, 5]]}
    d.update(over)
    return json.dumps(d)


def test_json_parses(tmp_path):
    g = load_json(_write(tmp_path, "m.json", _json_map()))
    assert g.obstacles == {(5, 5), (6, 5)}
    assert g.start == (0, 0) and g.goal == (19, 19)


@pytest.mark.parametrize(
    "over, msg",
    [
        ({"width": 10}, "en az 20x20"),
        ({"obstacles": [[25, 1]]}, "harita dışında"),
        ({"obstacles": [[1, "2"]]}, "iki tam sayı"),
        ({"start": [5, 5]}, "engelin üzerinde"),
        ({"goal": [0, 99]}, "harita dışında"),
        ({"cell_size_m": -1}, "pozitif"),
    ],
)
def test_json_validation_errors(tmp_path, over, msg):
    with pytest.raises(MapFormatError, match=msg):
        load_json(_write(tmp_path, "m.json", _json_map(**over)))


def test_json_missing_field(tmp_path):
    with pytest.raises(MapFormatError, match="'obstacles' alanı eksik"):
        load_json(_write(tmp_path, "m.json", json.dumps({"width": 20, "height": 20})))


def test_json_syntax_error_reported(tmp_path):
    with pytest.raises(MapFormatError, match="geçersiz JSON"):
        load_json(_write(tmp_path, "m.json", "{ width: 20 "))


def test_unknown_extension(tmp_path):
    with pytest.raises(MapFormatError, match="uzantı"):
        load_map(_write(tmp_path, "m.txt", ""))


# ------------------------------------------------------------ model
def test_neighbors_4_and_no_corner_cutting():
    g = GridMap(3, 3, {(1, 0)})
    assert {n for n, _ in g.neighbors((0, 0))} == {(0, 1)}
    # (0,0) -> (1,1) çaprazı, (1,0) engelli olduğu için yasak (köşe kesme)
    assert (1, 1) not in {n for n, _ in g.neighbors((0, 0), diagonal=True)}
    # merkezden 8 komşu: engelli (1,0) hariç, köşe kesen çaprazlar hariç
    diag = {n for n, _ in g.neighbors((1, 1), diagonal=True)}
    assert (1, 0) not in diag and (0, 0) not in diag and (2, 0) not in diag
    assert {(0, 2), (2, 2), (0, 1), (2, 1), (1, 2)} <= diag
