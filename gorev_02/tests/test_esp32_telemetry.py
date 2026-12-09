"""Çapraz doğrulama: ESP32 kodunun ürettiği telemetri paketleri Python çözücüsüyle açılır.

sketch.ino masaüstünde (sahte Arduino ortamıyla) derlenir, kısa bir senaryo çalıştırılır
ve seri porta yazdığı "TLM ..." satırları ika.telemetry.TelemetryPacket.decode ile çözülür.
Bilgisayarda g++ yoksa test atlanır.
"""

import shutil
import subprocess

import pytest

from conftest import ROOT
from ika.telemetry import Status, TelemetryPacket

HOST = ROOT / "esp32_engelden_kacan_arac" / "host_test"


@pytest.mark.skipif(shutil.which("g++") is None, reason="g++ bulunamadı")
@pytest.mark.parametrize("irq", [1, 0])
def test_esp32_packets_decode_in_python(tmp_path, irq):
    exe = tmp_path / f"tlm_{irq}"
    subprocess.run(
        ["g++", "-std=gnu++11", f"-DUSE_ECHO_INTERRUPT={irq}", "-I", str(HOST),
         str(HOST / "test_sketch.cpp"), "-o", str(exe)],
        check=True, capture_output=True,
    )
    out = subprocess.run([str(exe), "--dump-tlm"], check=True, capture_output=True, text=True).stdout
    lines = [ln for ln in out.splitlines() if ln.startswith("TLM ")]
    packets = [TelemetryPacket.decode(bytes.fromhex(ln[4:])) for ln in lines]  # CRC burada da doğrulanır

    assert len(packets) == 7
    assert all(p.vehicle_id == 2 and p.battery_pct == 255 for p in packets)
    assert [p.seq for p in packets] == list(range(7))
    assert [p.timestamp_ms for p in packets] == [500 * (i + 1) for i in range(7)]
    statuses = [p.status for p in packets]
    assert statuses[0] == Status.MOVING and statuses[-1] == Status.MOVING
    assert Status.AVOIDING in statuses  # engelde kaçış manevrası raporlandı
    assert packets[0].speed_mps == pytest.approx(0.39)  # PWM 200 -> 0,39 m/s tahmini
    assert all(p.x_m == 0 and p.y_m == 0 and p.heading_deg == 0 for p in packets)
