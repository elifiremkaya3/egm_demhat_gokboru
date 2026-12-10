"""Canlı grafik çizimi ekransız (Agg) olarak denetlenir; pencere açılmaz."""

import matplotlib

matplotlib.use("Agg")

from matplotlib.backend_bases import MouseEvent  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from jet_yardimci import AYAR_DOSYASI  # noqa: E402
from jetmotor.ayarlar import ayarlari_yukle  # noqa: E402
from jetmotor.canli_grafik import CanliGrafik  # noqa: E402
from jetmotor.izleme import Durum, GuvenlikIzleyici  # noqa: E402
from jetmotor.simulator import MotorModeli  # noqa: E402
from jetmotor.toplayici import CanliTampon  # noqa: E402


def _goruntu(senaryo, t_son):
    a = ayarlari_yukle(AYAR_DOSYASI, senaryo=senaryo)
    model, iz = MotorModeli(a.simulator, a.senaryo), GuvenlikIzleyici(a)
    tampon = CanliTampon(a.grafik.pencere_s, a.test.ornekleme_hz)
    tampon.basladi_isaretle()
    for i in range(int(t_son * a.test.ornekleme_hz) + 1):
        t = i / a.test.ornekleme_hz
        if iz.mandalli:
            model.yakit_kes()
        olcum = model.olc(t)
        if olcum is not None:
            tampon.ekle(t, olcum, iz.ornek_isle(t, olcum).gecersiz)
        iz.zaman_asimi_kontrol(t)
        tampon.durum_yaz(iz, t)
    return a, tampon.goruntu()


def _ciz(a, g):
    grafik = CanliGrafik(a, Figure())
    grafik.guncelle(g)
    grafik.fig.canvas.draw()
    return grafik


def test_baslamadan_once_hazir():
    a = ayarlari_yukle(AYAR_DOSYASI)
    grafik = _ciz(a, CanliTampon(a.grafik.pencere_s, a.test.ornekleme_hz).goruntu())
    assert grafik.durum_yazisi.get_text() == "HAZIR"
    assert grafik.eksen["devir"].get_title(loc="left") == "Devir: —"
    assert grafik.baslat_dugmesi.active and grafik.baslat_dugmesi.label.get_text() == "BAŞLAT"
    assert not grafik.acil_dugmesi.active  # başlamamış testte acil durdurma pasif


def test_calisirken_baslat_pasif_acil_durdur_etkin():
    a, g = _goruntu("normal", 5.0)
    grafik = _ciz(a, g)
    assert grafik.durum_yazisi.get_text() == "NORMAL"
    assert not grafik.baslat_dugmesi.active and grafik.baslat_dugmesi.label.get_text() == "ÇALIŞIYOR"
    assert grafik.acil_dugmesi.active


def _tikla(dugme):
    """Düğmenin ortasına gerçek bir fare basma + bırakma olayı gönderir."""
    canvas = dugme.ax.figure.canvas
    x, y = dugme.ax.transAxes.transform((0.5, 0.5))
    for ad in ("button_press_event", "button_release_event"):
        canvas.callbacks.process(ad, MouseEvent(ad, canvas, x, y, button=1))


def test_tiklama_yalniz_etkin_dugmede_calisir():
    a = ayarlari_yukle(AYAR_DOSYASI)
    cagrilar = []
    grafik = CanliGrafik(a, Figure(), baslat=lambda: cagrilar.append("baslat"),
                         elle_durdur=lambda: cagrilar.append("acil"))
    grafik.fig.canvas.draw()
    _tikla(grafik.acil_dugmesi)   # başlamadan önce pasif: yok sayılır
    _tikla(grafik.baslat_dugmesi)
    assert cagrilar == ["baslat"]


def test_uyari_ve_geri_sayim():
    a, g = _goruntu("asiri_sicaklik", 31.9)
    assert g.durum == Durum.UYARI
    grafik = _ciz(a, g)
    assert grafik.durum_yazisi.get_text() == "UYARI"
    assert "Egzoz sıcaklığı" in grafik.bilgi_yazisi.get_text() and "/ 2,0 s" in grafik.bilgi_yazisi.get_text()


def test_baglanti_yokken_eski_deger_gosterilmez():
    a, g = _goruntu("baglanti_kopmasi", 27.0)
    grafik = _ciz(a, g)
    assert grafik.durum_yazisi.get_text() == "GÜVENLİ DURUM"
    assert grafik.eksen["devir"].get_title(loc="left") == "Devir: veri yok"


def test_gecersiz_deger_grafikte_bosluk():
    a, g = _goruntu("sacma_deger", 25.1)
    grafik = _ciz(a, g)
    assert grafik.eksen["devir"].get_title(loc="left") == "Devir: geçersiz değer"
    assert g.degerler["devir"][-1] != g.degerler["devir"][-1]  # NaN
