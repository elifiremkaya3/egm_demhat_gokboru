"""Simülatör ve senaryolar. Senaryolar gerçek zaman beklenmeden, sanal saatle hızlı çalıştırılır."""

import queue
import time
from dataclasses import replace
from datetime import datetime

import pytest

from jet_yardimci import AYAR_DOSYASI, varsayilan_ayarlar
from jetmotor.ayarlar import KANALLAR, ayarlari_yukle
from jetmotor.izleme import Durum, GuvenlikIzleyici, OlayTipi
from jetmotor.simulator import SACMA_DEVIR_DEGERI, MotorModeli, SensorSimulatoru


@pytest.fixture
def ayarlar():
    return varsayilan_ayarlar()


def senaryo_calistir(senaryo, tohum=None):
    """Veri toplama döngüsünün mantığını sanal saatle yürütür."""
    a = ayarlari_yukle(AYAR_DOSYASI, senaryo=senaryo)
    if tohum is not None:
        a = replace(a, simulator=replace(a.simulator, tohum=tohum))
    model = MotorModeli(a.simulator, a.senaryo)
    iz = GuvenlikIzleyici(a)
    hz = a.test.ornekleme_hz
    olaylar, olcumler = [], []
    for i in range(int(a.test.sure_s * hz)):
        t = i / hz
        if iz.mandalli:
            model.yakit_kes()
        olcum = model.olc(t)
        if olcum is not None:
            olcumler.append((t, olcum))
            olaylar += iz.ornek_isle(t, olcum).olaylar
        olaylar += iz.zaman_asimi_kontrol(t)
    return a, iz, olaylar, olcumler


def _tipler(olaylar):
    return [o.tip for o in olaylar]


def test_ayni_tohum_ayni_veri(ayarlar):
    a = MotorModeli(ayarlar.simulator, ayarlar.senaryo)
    b = MotorModeli(ayarlar.simulator, ayarlar.senaryo)
    assert [a.olc(i / 20) for i in range(200)] == [b.olc(i / 20) for i in range(200)]


def test_gaz_profili_aradegerleme(ayarlar):
    m = MotorModeli(ayarlar.simulator, ayarlar.senaryo)
    assert m.gaz(0) == 0 and m.gaz(13) == pytest.approx(0.5) and m.gaz(30) == 1 and m.gaz(999) == 0


def test_normal_senaryoda_sinir_asimi_yok():
    _, iz, olaylar, olcumler = senaryo_calistir("normal")
    assert olaylar == [] and iz.durum == Durum.NORMAL
    tam_gaz = [o for t, o in olcumler if 25 <= t <= 38]
    assert min(o["devir"] for o in tam_gaz) > 140000  # motor gerçekten tam gaza çıkıyor


def test_kisa_asim_uyari_verir_acil_durdurmaz():
    _, iz, olaylar, _ = senaryo_calistir("kisa_asim")
    assert OlayTipi.SINIR_ASIMI in _tipler(olaylar)
    assert OlayTipi.ACIL_DURDURMA not in _tipler(olaylar)
    assert iz.durum == Durum.NORMAL


def test_asiri_sicaklik_acil_durdurur_ve_motor_durur():
    a, iz, olaylar, olcumler = senaryo_calistir("asiri_sicaklik")
    acil = [o for o in olaylar if o.tip == OlayTipi.ACIL_DURDURMA]
    assert len(acil) == 1 and acil[0].kanal == "egzoz_sicakligi"
    assert iz.durum == Durum.ACIL_DURDURMA
    sonra = [o for t, o in olcumler if t > acil[0].t_s + 6]
    assert max(o["devir"] for o in sonra) < a.simulator.devir_rolanti  # yakıt kesildi, motor duruyor
    assert max(o["yakit_akisi"] for o in sonra) < 5 * a.simulator.gurultu["yakit_akisi"]  # yalnız gürültü


def test_baglanti_kopmasi_guvenli_durum():
    a, iz, olaylar, olcumler = senaryo_calistir("baglanti_kopmasi")
    kopma = next(o for o in olaylar if o.tip == OlayTipi.BAGLANTI_KOPTU)
    beklenen = a.senaryo.ariza_baslangic_s + a.sensor.baglanti_zaman_asimi_s
    assert beklenen <= kopma.t_s <= beklenen + 0.1
    assert OlayTipi.BAGLANTI_GERI_GELDI in _tipler(olaylar)
    assert iz.durum == Durum.GUVENLI_DURUM


def test_sacma_deger_guvenli_durum():
    _, iz, olaylar, olcumler = senaryo_calistir("sacma_deger")
    ariza = next(o for o in olaylar if o.tip == OlayTipi.SENSOR_ARIZASI)
    assert ariza.kanal == "devir" and ariza.deger == SACMA_DEVIR_DEGERI
    assert iz.durum == Durum.GUVENLI_DURUM


def test_takometre_ve_debimetre_eksi_okumaz():
    _, _, _, olcumler = senaryo_calistir("asiri_sicaklik")  # motor durunca değerler sıfır civarında
    assert all(o["devir"] >= 0 and o["yakit_akisi"] >= 0 for _, o in olcumler)


def test_sensor_saniyede_en_az_10_ornek_uretir():
    a = ayarlari_yukle(AYAR_DOSYASI, ornekleme_hz=10)
    k = queue.Queue()
    sim = SensorSimulatoru(a, k, time.perf_counter(), datetime.now())
    sim.baslat()
    time.sleep(2.0)
    sim.durdur()
    paketler = [k.get_nowait() for _ in range(k.qsize())]
    assert len(paketler) >= 20
    assert all(set(p.degerler) == set(KANALLAR) for p in paketler)
    assert all(p.gaz_komutu_yuzde == 0.0 and not p.yakit_kesik for p in paketler)  # ilk 2 s rölanti
    zamanlar = [p.t_s for p in paketler]
    assert zamanlar == sorted(zamanlar)


def test_kritik_sicaklik_aninda_acil_durdurur():
    _, iz, olaylar, _ = senaryo_calistir("kritik_sicaklik")
    kritik = next(o for o in olaylar if o.tip == OlayTipi.KRITIK_SINIR_ASIMI)
    assert kritik.kanal == "egzoz_sicakligi" and 25.0 < kritik.t_s < 25.5  # 2 s beklenmedi
    assert OlayTipi.ACIL_DURDURMA not in _tipler(olaylar)
    assert iz.durum == Durum.ACIL_DURDURMA


def test_alev_sonmesi_alt_sinirla_durdurulur():
    _, iz, olaylar, olcumler = senaryo_calistir("alev_sonmesi")
    acil = next(o for o in olaylar if o.tip == OlayTipi.ACIL_DURDURMA)
    assert acil.kanal == "devir" and acil.sinir == 30000 and iz.durum == Durum.ACIL_DURDURMA
    # alev söndükten sonra yakıt kesilene kadar yakıt akmaya devam etti (tehlike buydu)
    assert min(o["yakit_akisi"] for t, o in olcumler if 25.5 < t < acil.t_s) > 50
    assert max(o["yakit_akisi"] for t, o in olcumler if t > acil.t_s + 2) < 20


def test_donmus_sensor_bir_saniyede_yakalanir():
    a, iz, olaylar, _ = senaryo_calistir("donmus_sensor")
    dondu = next(o for o in olaylar if o.tip == OlayTipi.SENSOR_DONDU)
    assert dondu.kanal == "egzoz_sicakligi"
    assert dondu.t_s == pytest.approx(a.senaryo.ariza_baslangic_s + a.sensor.donma_suresi_s, abs=0.06)
    assert iz.durum == Durum.GUVENLI_DURUM


@pytest.mark.parametrize("tohum", range(25))
def test_normal_senaryo_farkli_gurultuyle_de_yanlis_alarm_vermez(tohum):
    _, iz, olaylar, _ = senaryo_calistir("normal", tohum=tohum)
    assert olaylar == [] and iz.durum == Durum.NORMAL
