"""Araç -> yer istasyonu telemetri paketi (Madde 04).

Paket yapısı (27 bayt, little-endian, dolgu baytı yok)::

    Ofset Boyut Alan            Tip       Birim / ölçek
    0     2     senkron         uint8[2]  0xAA 0x55
    2     1     protokol sürümü uint8     1
    3     1     mesaj tipi      uint8     0x01 = telemetri
    4     1     araç kimliği    uint8     1..255
    5     2     sıra numarası   uint16    0..65535, taşmada 0'a döner
    7     4     zaman damgası   uint32    ms (görev başlangıcından)
    11    4     konum X         float32   m (doğu)
    15    4     konum Y         float32   m (güney)
    19    2     yön             uint16    0.01 derece, 0 = kuzey, saat yönünde
    21    2     hız             uint16    0.01 m/s (cm/s)
    23    1     batarya         uint8     %, 0..100; 255 = bilinmiyor
    24    1     durum kodu      uint8     ``Status`` tablosu
    25    2     CRC-16          uint16    CRC-16/CCITT-FALSE, bayt 2..24 üzerinden

Senkron baytları CRC'ye dahil değildir; CRC sürümden durum koduna kadar
olan 23 baytı korur.
"""

from __future__ import annotations

import math
import struct
from dataclasses import asdict, dataclass
from enum import IntEnum
from typing import Dict, List

SYNC = b"\xAA\x55"
PROTOCOL_VERSION = 1
MSG_TELEMETRY = 0x01
BATTERY_UNKNOWN = 0xFF

_BODY = struct.Struct("<BBBHIffHHBB")  # sürüm .. durum kodu
_CRC = struct.Struct("<H")
BODY_SIZE = _BODY.size  # 23
PACKET_SIZE = len(SYNC) + BODY_SIZE + _CRC.size  # 27


class Status(IntEnum):
    """Durum kodları. Simülasyon (Madde 03) ve ESP32 aracı (Madde 05) ortak kullanır."""

    IDLE = 0  # Beklemede (görev başlamadı)
    MOVING = 1  # Rotada ilerliyor
    OBSTACLE_STOP = 2  # Engel algılandı, araç durdu
    REPLANNING = 3  # Rota yeniden hesaplanıyor
    GOAL_REACHED = 4  # Hedefe ulaştı
    NO_PATH = 5  # Hedefe rota yok, araç güvenli durumda bekliyor
    AVOIDING = 6  # Kaçış manevrası (geri gelme / dönme)
    FAULT = 7  # Arıza (sensör / batarya)


STATUS_TR: Dict[Status, str] = {
    Status.IDLE: "BEKLEMEDE",
    Status.MOVING: "HAREKET",
    Status.OBSTACLE_STOP: "ENGEL_DURDU",
    Status.REPLANNING: "ROTA_HESAPLANIYOR",
    Status.GOAL_REACHED: "HEDEFE_ULASTI",
    Status.NO_PATH: "ROTA_YOK",
    Status.AVOIDING: "KACIS_MANEVRASI",
    Status.FAULT: "ARIZA",
}


class TelemetryError(ValueError):
    """Paket çözülemediğinde (uzunluk, senkron, sürüm, CRC) fırlatılır."""


def crc16_ccitt(data: bytes, init: int = 0xFFFF) -> int:
    """CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF, yansıtma yok, xorout 0).

    Kontrol değeri: ``crc16_ccitt(b"123456789") == 0x29B1``.
    """
    crc = init
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return crc


@dataclass(frozen=True)
class TelemetryPacket:
    seq: int
    timestamp_ms: int
    x_m: float
    y_m: float
    heading_deg: float
    speed_mps: float
    battery_pct: float  # 255 (BATTERY_UNKNOWN) = ölçüm yok
    status: Status
    vehicle_id: int = 1

    # ------------------------------------------------------------ kodlama
    def encode(self) -> bytes:
        if not 1 <= self.vehicle_id <= 255:
            raise TelemetryError(f"Araç kimliği 1..255 olmalı: {self.vehicle_id}")
        if not all(math.isfinite(v) for v in (self.x_m, self.y_m, self.heading_deg, self.speed_mps)):
            raise TelemetryError("Konum, yön ve hız sonlu sayılar olmalı.")

        heading_cdeg = int(round((self.heading_deg % 360.0) * 100)) % 36000
        speed_cms = min(max(int(round(self.speed_mps * 100)), 0), 0xFFFF)
        if self.battery_pct == BATTERY_UNKNOWN:
            battery = BATTERY_UNKNOWN
        else:
            battery = min(max(int(round(self.battery_pct)), 0), 100)

        body = _BODY.pack(
            PROTOCOL_VERSION,
            MSG_TELEMETRY,
            self.vehicle_id,
            self.seq & 0xFFFF,
            self.timestamp_ms & 0xFFFFFFFF,
            self.x_m,
            self.y_m,
            heading_cdeg,
            speed_cms,
            battery,
            int(Status(self.status)),
        )
        return SYNC + body + _CRC.pack(crc16_ccitt(body))

    # ------------------------------------------------------------ çözme
    @classmethod
    def decode(cls, data: bytes) -> "TelemetryPacket":
        if len(data) != PACKET_SIZE:
            raise TelemetryError(f"Paket boyu {len(data)} bayt, {PACKET_SIZE} bekleniyordu.")
        if data[:2] != SYNC:
            raise TelemetryError("Senkron baytları hatalı.")
        body = data[2 : 2 + BODY_SIZE]
        (crc_rx,) = _CRC.unpack(data[2 + BODY_SIZE :])
        crc_calc = crc16_ccitt(body)
        if crc_rx != crc_calc:
            raise TelemetryError(f"CRC hatası: gelen 0x{crc_rx:04X}, hesaplanan 0x{crc_calc:04X}.")
        (ver, msg, vid, seq, ts, x, y, hdg, spd, bat, st) = _BODY.unpack(body)
        if ver != PROTOCOL_VERSION:
            raise TelemetryError(f"Desteklenmeyen protokol sürümü: {ver}")
        if msg != MSG_TELEMETRY:
            raise TelemetryError(f"Beklenmeyen mesaj tipi: 0x{msg:02X}")
        try:
            status = Status(st)
        except ValueError as exc:
            raise TelemetryError(f"Bilinmeyen durum kodu: {st}") from exc
        return cls(seq, ts, x, y, hdg / 100.0, spd / 100.0, float(bat), status, vid)

    def to_row(self) -> Dict[str, object]:
        row = asdict(self)
        row["status"] = int(self.status)
        row["status_name"] = STATUS_TR[self.status]
        row["packet_hex"] = self.encode().hex(" ").upper()
        return row


class TelemetryStreamParser:
    """Bayt akışından paketleri ayıklar (seri hat / telsiz modemi için).

    Gürültü baytlarını atlar, yarım gelen paketi bir sonraki ``feed`` çağrısına
    saklar, geçersiz çerçeveyi (CRC, sürüm, sahte senkron) sayar ve senkronu yeniden yakalar.
    """

    def __init__(self) -> None:
        self._buf = bytearray()
        self.rejected_frames = 0  # CRC/sürüm hatası veya sahte senkron
        self.dropped_bytes = 0

    def feed(self, chunk: bytes) -> List[TelemetryPacket]:
        self._buf.extend(chunk)
        packets: List[TelemetryPacket] = []
        while True:
            idx = self._buf.find(SYNC)
            if idx < 0:
                # Son bayt 0xAA ise bir sonraki parçada 0x55 gelebilir: sakla.
                keep = 1 if self._buf.endswith(SYNC[:1]) else 0
                self.dropped_bytes += len(self._buf) - keep
                del self._buf[: len(self._buf) - keep]
                return packets
            if idx:
                self.dropped_bytes += idx
                del self._buf[:idx]
            if len(self._buf) < PACKET_SIZE:
                return packets
            frame = bytes(self._buf[:PACKET_SIZE])
            try:
                packets.append(TelemetryPacket.decode(frame))
                del self._buf[:PACKET_SIZE]
            except TelemetryError:
                # Sahte senkron veya bozuk paket: 1 bayt kaydırıp yeniden ara.
                self.rejected_frames += 1
                self.dropped_bytes += 1
                del self._buf[:1]
