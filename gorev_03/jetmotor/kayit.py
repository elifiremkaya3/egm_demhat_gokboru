"""Test klasörü, zaman damgalı CSV veri kaydı ve olay kaydı.

Her test kendi klasörüne yazılır::

    kayitlar/test_20261209_163012_asiri_sicaklik/
        veri.csv           her sensör örneği (zaman damgası, gaz komutu, ham değerler, geçersiz kanallar, durum)
        olaylar.csv        uyarı, acil durdurma, sensör arızası, yakıt kesme ...
        ayarlar.toml       testte kullanılan ayar dosyasının kopyası
        test_bilgisi.json  senaryo, örnekleme hızı, komut satırı değişiklikleri
        rapor.md, grafik.png   (test bitince rapor modülü üretir)

Dosyalar satır tamponlu açılır: her satır yazıldığı anda diske gider, program
beklenmedik şekilde kapansa bile o ana kadarki veri kaybolmaz.
"""

from __future__ import annotations

import csv
import json
import platform
import shutil
from datetime import datetime, timedelta
from pathlib import Path

from .ayarlar import KANAL_TANIMLARI, KANALLAR, Ayarlar
from .izleme import Durum, Olay
from .simulator import SensorPaketi

VERI_DOSYASI = "veri.csv"
OLAY_DOSYASI = "olaylar.csv"
AYAR_KOPYASI = "ayarlar.toml"
BILGI_DOSYASI = "test_bilgisi.json"
CSV_KODLAMA = "utf-8-sig"  # BOM: Excel Türkçe karakterleri doğru göstersin

VERI_BASLIGI = ["zaman", "t_s", "gaz_komutu_yuzde", "yakit_kesik", *(k.sutun for k in KANAL_TANIMLARI),
                "gecersiz_kanallar", "durum"]
OLAY_BASLIGI = ["zaman", "t_s", "olay", "kanal", "deger", "sinir", "durum", "aciklama"]


def kayit_klasoru_olustur(ayarlar: Ayarlar, ust_klasor: Path, degisiklikler: dict,
                          baslangic: datetime) -> Path:
    """Teste özel klasörü açar, ayar dosyasını kopyalar ve test bilgisini yazar."""
    ad = f"test_{baslangic:%Y%m%d_%H%M%S}_{ayarlar.senaryo.aktif}"
    klasor = ust_klasor / ad
    sira = 2
    while klasor.exists():
        klasor = ust_klasor / f"{ad}_{sira}"
        sira += 1
    klasor.mkdir(parents=True)
    shutil.copyfile(ayarlar.kaynak, klasor / AYAR_KOPYASI)
    bilgi = {
        "baslangic": baslangic.isoformat(timespec="milliseconds"),
        "senaryo": ayarlar.senaryo.aktif,
        "sure_s": ayarlar.test.sure_s,
        "ornekleme_hz": ayarlar.test.ornekleme_hz,
        "ayar_dosyasi": ayarlar.kaynak.name,
        "komut_satiri_degisiklikleri": degisiklikler,
        "python": platform.python_version(),
        "isletim_sistemi": platform.platform(),
    }
    (klasor / BILGI_DOSYASI).write_text(json.dumps(bilgi, ensure_ascii=False, indent=2), encoding="utf-8")
    return klasor


def _sayi(deger: float | None, basamak: int = 2) -> str:
    return "" if deger is None else f"{deger:.{basamak}f}"


class _CsvDosyasi:
    def __init__(self, yol: Path, baslik: list[str]):
        self._dosya = open(yol, "w", newline="", encoding=CSV_KODLAMA, buffering=1)
        self._yazici = csv.writer(self._dosya)
        self._yazici.writerow(baslik)
        self.satir_sayisi = 0

    def _yaz(self, satir: list[str]) -> None:
        self._yazici.writerow(satir)
        self.satir_sayisi += 1

    def kapat(self) -> None:
        if not self._dosya.closed:
            self._dosya.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.kapat()


class VeriKaydedici(_CsvDosyasi):
    def __init__(self, yol: Path):
        super().__init__(yol, VERI_BASLIGI)

    def yaz(self, paket: SensorPaketi, gecersiz: tuple[str, ...], durum: Durum) -> None:
        self._yaz([
            paket.zaman.isoformat(timespec="milliseconds"),
            f"{paket.t_s:.3f}",
            f"{paket.gaz_komutu_yuzde:.1f}",
            "1" if paket.yakit_kesik else "0",
            *(_sayi(paket.degerler.get(k)) for k in KANALLAR),
            ";".join(gecersiz),
            durum.value,
        ])


class OlayKaydedici(_CsvDosyasi):
    def __init__(self, yol: Path, baslangic: datetime):
        super().__init__(yol, OLAY_BASLIGI)
        self._baslangic = baslangic

    def yaz(self, olay: Olay) -> None:
        zaman = self._baslangic + timedelta(seconds=olay.t_s)
        self._yaz([
            zaman.isoformat(timespec="milliseconds"),
            f"{olay.t_s:.3f}",
            olay.tip.value,
            olay.kanal,
            _sayi(olay.deger),
            _sayi(olay.sinir),
            olay.durum.value,
            olay.aciklama,
        ])
