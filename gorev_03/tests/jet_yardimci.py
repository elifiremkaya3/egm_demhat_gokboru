"""Görev 3 testlerinin ortak yardımcıları.

Görev 2 ile birlikte çalıştırılabilsin diye:
* conftest.py yok: Görev 2 testleri ``from conftest import ROOT`` yapıyor, ikinci conftest çakışır.
* gorev_03 sys.path'in başına değil sonuna eklenir: iki görevde de ``main.py`` var; Görev 2'nin
  ``import main``'i kendi dosyasını bulmalı. Görev 3'ün main.py'si ``main_modulu()`` ile yüklenir.
"""

import importlib.util
import sys
from dataclasses import replace
from pathlib import Path

GOREV_03 = Path(__file__).resolve().parents[1]
if str(GOREV_03) not in sys.path:
    sys.path.append(str(GOREV_03))  # jetmotor paketi

from jetmotor.ayarlar import ayarlari_yukle  # noqa: E402

AYAR_DOSYASI = GOREV_03 / "ayarlar.toml"


def varsayilan_ayarlar():
    return ayarlari_yukle(AYAR_DOSYASI)


def kanal_degistir(ayarlar, kanal, **alanlar):
    """Bir kanalın sınır ayarlarını değiştirilmiş kopyasını döndürür."""
    kanallar = dict(ayarlar.kanallar)
    kanallar[kanal] = replace(kanallar[kanal], **alanlar)
    return replace(ayarlar, kanallar=kanallar)


def main_modulu():
    """gorev_03/main.py'yi Görev 2'nin main.py'siyle karışmayacak bir adla yükler."""
    spec = importlib.util.spec_from_file_location("gorev_03_main", GOREV_03 / "main.py")
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul
