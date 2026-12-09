"""Madde 04: telemetri paketi."""

import random
import struct

import pytest

from ika.telemetry import (
    BATTERY_UNKNOWN,
    PACKET_SIZE,
    STATUS_TR,
    Status,
    TelemetryError,
    TelemetryPacket,
    TelemetryStreamParser,
    crc16_ccitt,
)


def _pkt(**over):
    d = dict(seq=42, timestamp_ms=18000, x_m=11.0, y_m=6.0, heading_deg=180.0,
             speed_mps=1.0, battery_pct=90.6, status=Status.OBSTACLE_STOP)
    d.update(over)
    return TelemetryPacket(**d)


def test_crc_check_value():
    # CRC-16/CCITT-FALSE standart kontrol değeri
    assert crc16_ccitt(b"123456789") == 0x29B1


def test_packet_size_and_layout():
    raw = _pkt().encode()
    assert len(raw) == PACKET_SIZE == 27
    assert raw[:2] == b"\xAA\x55"
    assert raw[2] == 1 and raw[3] == 0x01 and raw[4] == 1  # sürüm, mesaj tipi, araç kimliği
    assert struct.unpack_from("<H", raw, 5)[0] == 42  # sıra no
    assert struct.unpack_from("<I", raw, 7)[0] == 18000  # zaman damgası
    assert struct.unpack_from("<ff", raw, 11) == (11.0, 6.0)  # konum
    assert struct.unpack_from("<HH", raw, 19) == (18000, 100)  # yön 0.01°, hız cm/s
    assert raw[23] == 91 and raw[24] == 2  # batarya %, durum kodu
    assert struct.unpack_from("<H", raw, 25)[0] == crc16_ccitt(raw[2:25])


def test_round_trip_random():
    rng = random.Random(7)
    for _ in range(500):
        p = _pkt(
            seq=rng.randrange(65536), timestamp_ms=rng.randrange(2**32),
            x_m=rng.uniform(-500, 500), y_m=rng.uniform(-500, 500),
            heading_deg=rng.uniform(0, 360), speed_mps=rng.uniform(0, 600),
            battery_pct=rng.randrange(101), status=rng.choice(list(Status)),
            vehicle_id=rng.randint(1, 255),
        )
        d = TelemetryPacket.decode(p.encode())
        assert (d.seq, d.timestamp_ms, d.status, d.vehicle_id) == (p.seq, p.timestamp_ms, p.status, p.vehicle_id)
        assert d.x_m == pytest.approx(p.x_m, abs=1e-4)
        assert d.y_m == pytest.approx(p.y_m, abs=1e-4)
        assert min(abs(d.heading_deg - p.heading_deg), 360 - abs(d.heading_deg - p.heading_deg)) <= 0.005 + 1e-9
        assert d.speed_mps == pytest.approx(p.speed_mps, abs=0.005 + 1e-9)
        assert d.battery_pct == p.battery_pct


def test_scaling_and_clamping():
    d = TelemetryPacket.decode(_pkt(heading_deg=359.999, speed_mps=-3, battery_pct=150, seq=70000).encode())
    assert d.heading_deg == 0.0  # 360'a yuvarlanan değer 0'a sarar
    assert d.speed_mps == 0.0 and d.battery_pct == 100 and d.seq == 70000 & 0xFFFF
    assert TelemetryPacket.decode(_pkt(heading_deg=-90).encode()).heading_deg == 270.0
    assert TelemetryPacket.decode(_pkt(battery_pct=BATTERY_UNKNOWN).encode()).battery_pct == 255


def test_every_status_has_turkish_name():
    assert set(STATUS_TR) == set(Status)
    assert [int(s) for s in Status] == list(range(8))


@pytest.mark.parametrize("pos", range(PACKET_SIZE))
def test_any_single_byte_corruption_is_rejected(pos):
    raw = bytearray(_pkt().encode())
    raw[pos] ^= 0x5A
    with pytest.raises(TelemetryError):
        TelemetryPacket.decode(bytes(raw))


def test_wrong_length_rejected():
    with pytest.raises(TelemetryError, match="Paket boyu"):
        TelemetryPacket.decode(_pkt().encode()[:-1])


def test_invalid_inputs_rejected():
    with pytest.raises(TelemetryError):
        _pkt(vehicle_id=0).encode()
    with pytest.raises(TelemetryError):
        _pkt(x_m=float("nan")).encode()


def test_stream_parser_resyncs_through_noise_and_split_chunks():
    pkts = [_pkt(seq=i, status=Status.MOVING) for i in range(20)]
    bad = bytearray(pkts[5].encode())
    bad[12] ^= 0xFF  # 6. paketin CRC'si bozuk
    stream = b"\x00\xAA\x13garbage" + b"".join(
        bytes(bad) if i == 5 else p.encode() for i, p in enumerate(pkts)
    ) + b"\xAA"
    parser = TelemetryStreamParser()
    out = []
    for i in range(0, len(stream), 7):  # 7 baytlık parçalar halinde gelsin
        out += parser.feed(stream[i : i + 7])
    assert [p.seq for p in out] == [i for i in range(20) if i != 5]
    assert parser.rejected_frames >= 1
