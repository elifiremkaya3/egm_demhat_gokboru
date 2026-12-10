import math

import pytest

from jet_yardimci import kanal_degistir, varsayilan_ayarlar
from jetmotor.izleme import Durum, GuvenlikIzleyici, OlayTipi


@pytest.fixture
def ayarlar():
    return varsayilan_ayarlar()


NORMAL = {"devir": 100000.0, "egzoz_sicakligi": 600.0, "itki": 50.0, "yakit_akisi": 200.0}
DT = 0.05  # 20 Hz


def _ornek(**degisen):
    return {**NORMAL, **degisen}


def _tipler(olaylar):
    return [o.tip for o in olaylar]


def _gurultulu(degerler, i):
    """Gerçek sensör gibi ardışık örnekler birebir aynı olmasın (aynı değerin tekrarı donma sayılır)."""
    return {k: v + (i % 2) * 1e-3 if isinstance(v, float) and math.isfinite(v) else v for k, v in degerler.items()}


def _calistir(izleyici, degerler_listesi, t0=0.0):
    """Örnekleri 20 Hz aralıkla verir; tüm olayları döndürür."""
    olaylar = []
    for i, degerler in enumerate(degerler_listesi):
        olaylar += izleyici.ornek_isle(t0 + i * DT, _gurultulu(degerler, i)).olaylar
    return olaylar


def test_normal_degerlerde_olay_yok(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)
    assert _calistir(iz, [NORMAL] * 100) == []
    assert iz.durum == Durum.NORMAL


def test_kisa_asim_yalniz_uyari(ayarlar):
    # egzoz sınırı 750, asim_suresi 2 s; 1 s aşım -> uyarı, acil durdurma yok
    iz = GuvenlikIzleyici(ayarlar)
    olaylar = _calistir(iz, [NORMAL] * 5)
    olaylar += _calistir(iz, [_ornek(egzoz_sicakligi=760.0)] * 20, t0=5 * DT)
    assert iz.durum == Durum.UYARI
    olaylar += _calistir(iz, [NORMAL] * 5, t0=25 * DT)
    assert _tipler(olaylar) == [OlayTipi.SINIR_ASIMI, OlayTipi.SINIR_NORMALE_DONDU]
    assert olaylar[0].durum == Durum.UYARI and olaylar[0].kanal == "egzoz_sicakligi"
    assert iz.durum == Durum.NORMAL and not iz.mandalli


def test_sureli_asim_acil_durdurma_ve_mandal(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)
    olaylar = _calistir(iz, [_ornek(egzoz_sicakligi=760.0)] * 41)  # t = 0 ... 2.0 s
    assert _tipler(olaylar) == [OlayTipi.SINIR_ASIMI, OlayTipi.ACIL_DURDURMA]
    assin = olaylar[-1]
    assert math.isclose(assin.t_s, 2.0) and assin.durum == Durum.ACIL_DURDURMA
    # değer normale dönse de durum mandallı kalır
    _calistir(iz, [NORMAL] * 20, t0=3.0)
    assert iz.durum == Durum.ACIL_DURDURMA and iz.mandal_t_s == assin.t_s


def test_sure_dolmadan_bir_ornek_eksik(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)
    _calistir(iz, [_ornek(egzoz_sicakligi=760.0)] * 40)  # t = 0 ... 1.95 s
    assert iz.durum == Durum.UYARI


def test_histerezis_gurultude_tek_asim_sayar(ayarlar):
    # 745 sınırın altında ama (750 - 10) üstünde: aşım bitmez, sayaç sıfırlanmaz
    iz = GuvenlikIzleyici(kanal_degistir(ayarlar, "egzoz_sicakligi", asim_suresi_s=100.0))
    salinim = [_ornek(egzoz_sicakligi=752.0), _ornek(egzoz_sicakligi=745.0)] * 30
    olaylar = _calistir(iz, salinim)
    assert _tipler(olaylar) == [OlayTipi.SINIR_ASIMI]


def test_histerezis_acil_durdurma_sayacini_gurultuyle_sifirlatmaz(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)
    salinim = [_ornek(egzoz_sicakligi=752.0), _ornek(egzoz_sicakligi=745.0)] * 25  # 2.45 s
    olaylar = _calistir(iz, salinim)
    assert OlayTipi.ACIL_DURDURMA in _tipler(olaylar)


def test_tek_sacma_deger_guvenli_duruma_gecirmez(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)
    sonuc = iz.ornek_isle(0.0, _ornek(devir=-32768.0))
    assert sonuc.gecersiz == ("devir",)
    assert _tipler(sonuc.olaylar) == [OlayTipi.GECERSIZ_DEGER]
    _calistir(iz, [NORMAL] * 5, t0=DT)
    sonuc = iz.ornek_isle(1.0, _ornek(devir=-1.0))  # sayaç sıfırlandı; yeni dizi yeniden 1'den başlar
    assert _tipler(sonuc.olaylar) == [OlayTipi.GECERSIZ_DEGER]
    assert iz.durum == Durum.NORMAL


def test_art_arda_sacma_deger_guvenli_durum(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)  # ardisik_gecersiz_esigi = 3
    olaylar = _calistir(iz, [_ornek(devir=-32768.0)] * 3)
    assert _tipler(olaylar) == [OlayTipi.GECERSIZ_DEGER, OlayTipi.SENSOR_ARIZASI]
    assert iz.durum == Durum.GUVENLI_DURUM and iz.mandalli


def test_nan_sonsuz_eksik_ve_metin_gecersiz(ayarlar):
    for kotu in (math.nan, math.inf, None, "abc", True):
        iz = GuvenlikIzleyici(ayarlar)
        assert iz.ornek_isle(0.0, _ornek(itki=kotu)).gecersiz == ("itki",), kotu


def test_gecersiz_kanal_digerlerinin_sinir_kontrolunu_engellemez(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)
    sonuc = iz.ornek_isle(0.0, _ornek(devir=-5.0, egzoz_sicakligi=800.0))
    assert set(_tipler(sonuc.olaylar)) == {OlayTipi.GECERSIZ_DEGER, OlayTipi.SINIR_ASIMI}


def test_baglanti_kopmasi_ve_geri_gelmesi(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)  # zaman aşımı 0,5 s
    iz.ornek_isle(1.0, NORMAL)
    assert iz.zaman_asimi_kontrol(1.45) == []
    olaylar = iz.zaman_asimi_kontrol(1.55)
    assert _tipler(olaylar) == [OlayTipi.BAGLANTI_KOPTU]
    assert iz.durum == Durum.GUVENLI_DURUM and iz.baglanti_yok
    assert iz.zaman_asimi_kontrol(2.0) == []  # aynı kopma bir kez kaydedilir
    olaylar = iz.ornek_isle(4.0, NORMAL).olaylar
    assert _tipler(olaylar) == [OlayTipi.BAGLANTI_GERI_GELDI]
    assert iz.durum == Durum.GUVENLI_DURUM and not iz.baglanti_yok


def test_hic_veri_gelmezse_de_kopma_algilanir(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)
    assert _tipler(iz.zaman_asimi_kontrol(0.6)) == [OlayTipi.BAGLANTI_KOPTU]


def test_ilk_mandal_sebebi_korunur(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)
    _calistir(iz, [_ornek(devir=160000.0)] * 11)  # devir 0,5 s -> acil durdurma
    assert iz.durum == Durum.ACIL_DURDURMA
    sebep = iz.mandal_sebebi
    olaylar = iz.zaman_asimi_kontrol(5.0)  # ardından sensör de kopsun
    assert _tipler(olaylar) == [OlayTipi.BAGLANTI_KOPTU]
    assert olaylar[0].durum == Durum.ACIL_DURDURMA  # kayda geçti ama durum değişmedi
    assert iz.mandal_sebebi == sebep


def test_elle_acil_durdurma(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)
    olaylar = iz.elle_acil_durdur(3.0)
    assert _tipler(olaylar) == [OlayTipi.ELLE_ACIL_DURDURMA]
    assert iz.durum == Durum.ACIL_DURDURMA and iz.mandal_t_s == 3.0


def test_asim_suresi_gosterimi(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)
    iz.ornek_isle(1.0, _ornek(egzoz_sicakligi=760.0))
    assert iz.asim_sureleri(1.75) == {"egzoz_sicakligi": 0.75}


# --- kritik sınır ---------------------------------------------------------------------------

def test_kritik_sinir_suresiz_acil_durdurur(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)  # egzoz: uyarı 750 (2 s), kritik 850
    olaylar = _calistir(iz, [NORMAL, _ornek(egzoz_sicakligi=870.0)])
    assert _tipler(olaylar) == [OlayTipi.SINIR_ASIMI, OlayTipi.KRITIK_SINIR_ASIMI]
    assert olaylar[-1].t_s == DT and olaylar[-1].sinir == 850 and iz.durum == Durum.ACIL_DURDURMA


def test_kritik_sinir_tanimsizsa_yalniz_sureli_kural(ayarlar):
    iz = GuvenlikIzleyici(kanal_degistir(ayarlar, "egzoz_sicakligi", kritik_sinir=None))
    _calistir(iz, [_ornek(egzoz_sicakligi=1100.0)] * 5)
    assert iz.durum == Durum.UYARI


# --- alt sınır (alev sönmesi) ---------------------------------------------------------------

def test_alt_sinir_calistirma_sirasinda_izlenmez(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)  # devir alt sınırı 30 000, histerezis 2 000
    ivmelenme = [_ornek(devir=float(d)) for d in range(0, 31000, 1000)]  # 0 -> 30 000 rpm, hep alt sınırın altı
    assert _calistir(iz, ivmelenme) == [] and iz.durum == Durum.NORMAL


def test_alt_sinir_devreye_girince_sureli_acil_durdurma(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)
    olaylar = _calistir(iz, [_ornek(devir=35000.0)] * 5)  # rölanti: alt sınır devrede
    olaylar += _calistir(iz, [_ornek(devir=25000.0)] * 11, t0=5 * DT)  # 0,5 s alt sınırın altında
    assert _tipler(olaylar) == [OlayTipi.SINIR_ASIMI, OlayTipi.ACIL_DURDURMA]
    assert olaylar[0].sinir == 30000 and "alt" in olaylar[0].aciklama


def test_mandaldan_sonra_alt_sinir_izlenmez(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)
    _calistir(iz, [_ornek(devir=35000.0)] * 5)
    iz.elle_acil_durdur(0.3)
    olaylar = _calistir(iz, [_ornek(devir=5000.0)] * 20, t0=0.35)  # yakıt kesildi, devir düşüyor: beklenen
    assert OlayTipi.SINIR_ASIMI not in _tipler(olaylar)


# --- donmuş sensör --------------------------------------------------------------------------

def test_donmus_sensor_guvenli_durum(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)  # donma_suresi 1,0 s
    olaylar = []
    for i in range(21):  # 0 ... 1,0 s boyunca birebir aynı EGT
        olaylar += iz.ornek_isle(i * DT, _gurultulu(NORMAL, i) | {"egzoz_sicakligi": 612.34}).olaylar
    assert _tipler(olaylar) == [OlayTipi.SENSOR_DONDU]
    assert olaylar[0].kanal == "egzoz_sicakligi" and iz.durum == Durum.GUVENLI_DURUM
    sonraki = iz.ornek_isle(21 * DT, _gurultulu(NORMAL, 21) | {"egzoz_sicakligi": 612.34})
    assert sonraki.gecersiz == ("egzoz_sicakligi",)  # donmuş değer ölçüm sayılmaz


def test_duran_motorun_sifir_okumasi_donma_sayilmaz(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)
    for i in range(60):  # 3 s boyunca devir ve yakıt tam 0 (geçerli aralığın alt ucu)
        sonuc = iz.ornek_isle(i * DT, _gurultulu(NORMAL, i) | {"devir": 0.0, "yakit_akisi": 0.0})
        assert sonuc.olaylar == []


# --- iki saat: bağlantı kontrolü paketin geliş zamanıyla --------------------------------------

def test_baglanti_kontrolu_sensor_saatini_degil_gelis_zamanini_kullanir(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)
    # Sensörün saati bizimkinden 5000 s ileride; paketler düzenli geliyor -> yanlış alarm olmamalı.
    for i in range(20):
        iz.ornek_isle(5000.0 + i * DT, _gurultulu(NORMAL, i), alis_t_s=i * DT)
        assert iz.zaman_asimi_kontrol(i * DT + 0.01) == []
    # Paketler kesilince alarm geliş zamanına göre çalar.
    assert iz.zaman_asimi_kontrol(19 * DT + 0.45) == []
    assert _tipler(iz.zaman_asimi_kontrol(19 * DT + 0.55)) == [OlayTipi.BAGLANTI_KOPTU]


def test_veri_boslugundan_sonra_ayni_deger_donma_sayilmaz(ayarlar):
    iz = GuvenlikIzleyici(ayarlar)
    iz.ornek_isle(1.0, NORMAL)
    iz.zaman_asimi_kontrol(1.6)
    olaylar = iz.ornek_isle(4.0, NORMAL).olaylar  # bağlantı geri geldi, ilk paket kopmadan öncekiyle aynı
    assert _tipler(olaylar) == [OlayTipi.BAGLANTI_GERI_GELDI]
