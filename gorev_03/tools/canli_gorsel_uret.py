"""README'deki canlı pencere görsellerini (docs/canli_*.png) üretir.

Motor modeli ve güvenlik izleyici sanal saatle (beklemeden) çalıştırılır; canlı pencerenin
kullandığı CanliGrafik sınıfı ekransız bir Figure'a çizilir.

    python gorev_03/tools/canli_gorsel_uret.py
"""

import sys
from pathlib import Path

GOREV_03 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(GOREV_03))

import matplotlib  # noqa: E402

matplotlib.use("Agg")

from matplotlib.figure import Figure  # noqa: E402

from jetmotor.ayarlar import ayarlari_yukle  # noqa: E402
from jetmotor.canli_grafik import CanliGrafik  # noqa: E402
from jetmotor.izleme import GuvenlikIzleyici  # noqa: E402
from jetmotor.simulator import MotorModeli  # noqa: E402
from jetmotor.toplayici import CanliTampon  # noqa: E402

GORSELLER = [
    ("canli_uyari", "asiri_sicaklik", 31.9),         # EGT sınır üstünde, acil durdurmaya geri sayım
    ("canli_guvenli_durum", "baglanti_kopmasi", 27.0),  # sensör verisi kesildi
]


def canli_goruntu(senaryo: str, t_son: float):
    a = ayarlari_yukle(GOREV_03 / "ayarlar.toml", senaryo=senaryo)
    model, izleyici = MotorModeli(a.simulator, a.senaryo), GuvenlikIzleyici(a)
    tampon = CanliTampon(a.grafik.pencere_s, a.test.ornekleme_hz)
    tampon.basladi_isaretle()
    for i in range(int(t_son * a.test.ornekleme_hz) + 1):
        t = i / a.test.ornekleme_hz
        if izleyici.mandalli:
            model.yakit_kes()
        olcum = model.olc(t)
        if olcum is not None:
            tampon.ekle(t, olcum, izleyici.ornek_isle(t, olcum).gecersiz)
        izleyici.zaman_asimi_kontrol(t)
        tampon.durum_yaz(izleyici, t)
    return a, tampon.goruntu()


if __name__ == "__main__":
    for ad, senaryo, t_son in GORSELLER:
        ayarlar, goruntu = canli_goruntu(senaryo, t_son)
        fig = Figure(figsize=(12, 7.5), dpi=90)
        CanliGrafik(ayarlar, fig).guncelle(goruntu)
        yol = GOREV_03 / "docs" / f"{ad}.png"
        fig.savefig(yol)
        print(f"{yol}  ({goruntu.durum})")
