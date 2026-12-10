import csv
import json
import statistics
import time
from dataclasses import replace
from datetime import datetime

import pytest

from jet_yardimci import AYAR_DOSYASI
from jetmotor.ayarlar import ayarlari_yukle
from jetmotor.kayit import (CSV_KODLAMA, OLAY_BASLIGI, OLAY_DOSYASI, VERI_BASLIGI, VERI_DOSYASI,
                            kayit_klasoru_olustur)
from jetmotor.rapor import rapor_uret
from jetmotor.toplayici import CanliTampon, TestOturumu, VeriToplayici


def _sentetik_kayit(tmp_path):
    """Değerleri bilinen küçük bir test klasörü."""
    a = ayarlari_yukle(AYAR_DOSYASI)
    klasor = kayit_klasoru_olustur(a, tmp_path, {}, datetime(2026, 12, 9, 12, 0, 0))
    egt = [700, 760, 770, 730, 700, 705, 710, 715, 720, 725]
    with open(klasor / VERI_DOSYASI, "w", newline="", encoding=CSV_KODLAMA) as f:
        w = csv.writer(f)
        w.writerow(VERI_BASLIGI)
        for i, e in enumerate(egt):
            devir = -32768 if i == 5 else 100000 + i
            w.writerow(["", f"{i * 0.05:.3f}", "0.0", "0", devir, e, 50, 200, "devir" if i == 5 else "", "NORMAL"])
    with open(klasor / OLAY_DOSYASI, "w", newline="", encoding=CSV_KODLAMA) as f:
        w = csv.writer(f)
        w.writerow(OLAY_BASLIGI)
        w.writerow(["", "0.050", "SINIR_ASIMI", "egzoz_sicakligi", "760", "750", "UYARI", ""])
        w.writerow(["", "0.150", "SINIR_NORMALE_DONDU", "egzoz_sicakligi", "730", "750", "NORMAL", ""])
        w.writerow(["", "0.500", "TEST_BITTI", "", "", "", "NORMAL", "test süresi doldu"])
    return klasor, egt


def test_istatistikler_dogru_ve_gecersiz_deger_katilmaz(tmp_path):
    klasor, egt = _sentetik_kayit(tmp_path)
    rapor, ozet = rapor_uret(klasor)
    k = {x.anahtar: x for x in ozet.kanallar}
    assert k["egzoz_sicakligi"].en_yuksek == 770
    assert k["egzoz_sicakligi"].ortalama == pytest.approx(statistics.fmean(egt))
    assert k["egzoz_sicakligi"].std == pytest.approx(statistics.stdev(egt))
    assert k["egzoz_sicakligi"].asim_sayisi == 1
    assert k["egzoz_sicakligi"].asim_suresi_s == pytest.approx(0.10)  # aşım 0,05 s'den 0,15 s'ye
    gecerli_devir = [100000 + i for i in range(10) if i != 5]
    assert k["devir"].gecerli_ornek == 9
    assert k["devir"].ortalama == pytest.approx(statistics.fmean(gecerli_devir))
    assert ozet.gecersiz_ornek_sayisi == 1
    assert ozet.hz_olculen == pytest.approx(20)
    assert ozet.mandal is None and ozet.son_durum == "NORMAL"
    metin = rapor.read_text(encoding="utf-8")
    assert "| Egzoz sıcaklığı | °C | 770,0 |" in metin
    assert (klasor / "grafik.png").stat().st_size > 10_000


def test_uctan_uca_kayit_ve_rapor(tmp_path):
    """Gerçek iş parçacıklarıyla kısa test: bağlantı 1 s'de kopar, güvenli duruma geçilir, rapor üretilir."""
    a = ayarlari_yukle(AYAR_DOSYASI, sure_s=6)
    a = replace(a, senaryo=replace(a.senaryo, aktif="baglanti_kopmasi", ariza_baslangic_s=1.0, kopma_suresi_s=1.0),
                test=replace(a.test, mandal_sonrasi_kayit_s=1.5))
    baslangic = datetime.now()
    klasor = kayit_klasoru_olustur(a, tmp_path, {}, baslangic)
    tampon = CanliTampon(a.grafik.pencere_s, a.test.ornekleme_hz)
    satirlar = []
    t0 = time.perf_counter()
    sebep = VeriToplayici(a, klasor, baslangic, tampon, yazdir=satirlar.append).calistir()
    sure = time.perf_counter() - t0
    assert "GUVENLI_DURUM" in sebep and 2.9 < sure < 4.5   # 1 + 0,5 s zaman aşımı + 1,5 s kayıt

    with open(klasor / OLAY_DOSYASI, newline="", encoding=CSV_KODLAMA) as f:
        olaylar = [s["olay"] for s in csv.DictReader(f)]
    assert olaylar[0] == "TEST_BASLADI" and olaylar[-1] == "TEST_BITTI"
    for beklenen in ("BAGLANTI_KOPTU", "YAKIT_KESILDI", "BAGLANTI_GERI_GELDI"):
        assert beklenen in olaylar
    with open(klasor / VERI_DOSYASI, newline="", encoding=CSV_KODLAMA) as f:
        veri = list(csv.DictReader(f))
    assert list(veri[0]) == VERI_BASLIGI
    zamanlar = [float(s["t_s"]) for s in veri]
    assert len(veri) >= 10 * (sure - 1.0) * 0.9  # 1 s veri boşluğu hariç >= 10 Hz
    assert all(datetime.fromisoformat(s["zaman"]) for s in veri)
    assert max(b - a for a, b in zip(zamanlar, zamanlar[1:])) > 0.9  # kopma kayıtta görünüyor

    rapor, ozet = rapor_uret(klasor)
    assert ozet.mandal.olay == "BAGLANTI_KOPTU" and ozet.son_durum == "GUVENLI_DURUM"
    assert ozet.senaryo == "baglanti_kopmasi"
    assert ozet.hz_olculen == pytest.approx(a.test.ornekleme_hz, rel=0.1)
    assert json.loads((klasor / "test_bilgisi.json").read_text(encoding="utf-8"))["senaryo"] == "baglanti_kopmasi"
    assert tampon.goruntu().bitis_sebebi == sebep


def test_oturum_baslat_a_basilinca_baslar_ve_bir_kez_baslar(tmp_path):
    a = ayarlari_yukle(AYAR_DOSYASI, sure_s=1.0)
    satirlar = []
    oturum = TestOturumu(a, tmp_path, {"sure_s": 1.0}, yazdir=satirlar.append)
    assert not oturum.basladi and list(tmp_path.iterdir()) == []  # BAŞLAT'tan önce kayıt yok
    assert not oturum.tampon.goruntu().basladi
    assert oturum.baslat() is True
    assert oturum.baslat() is False  # ikinci basış yok sayılır
    oturum.bekle(zaman_asimi_s=5)
    assert len(list(tmp_path.iterdir())) == 1 and (oturum.klasor / "veri.csv").exists()
    g = oturum.tampon.goruntu()
    assert g.basladi and g.bitis_sebebi == "test süresi doldu"
    assert satirlar[0].startswith("Jet motoru izleme")
    assert oturum.toplayici.hata is None


def test_kararli_bolge_istatistigi_gecisleri_karistirmaz(tmp_path):
    """0-10 s rölanti (1000 rpm), 10-20 s tam gaz (2000 rpm), 17 s'de devir çöküyor (alev sönmesi gibi).
    Kararlı pencereler: rölanti 5-10 s, tam gaz yalnız 15-17 s (komut hâlâ %100 olsa da)."""
    a = ayarlari_yukle(AYAR_DOSYASI)
    klasor = kayit_klasoru_olustur(a, tmp_path, {}, datetime(2026, 12, 9, 12, 0, 0))
    with open(klasor / VERI_DOSYASI, "w", newline="", encoding=CSV_KODLAMA) as f:
        w = csv.writer(f)
        w.writerow(VERI_BASLIGI)
        for i in range(400):
            t = i * 0.05
            gaz = 0.0 if t < 10 else 100.0
            gecis = t < 3 or 10 <= t < 13  # motorun oturmadığı ilk saniyeler: farklı değer
            devir = 1.0 if gecis else (1000.0 if gaz == 0 else 2000.0)
            if t >= 17:
                devir = 1500.0  # komut sabit ama devir bandın dışına düştü
            w.writerow(["", f"{t:.3f}", gaz, "0", devir, 500, 10, 100, "", "NORMAL"])
    with open(klasor / OLAY_DOSYASI, "w", newline="", encoding=CSV_KODLAMA) as f:
        w = csv.writer(f)
        w.writerow(OLAY_BASLIGI)
        w.writerow(["", "20.000", "TEST_BITTI", "", "", "", "NORMAL", "test süresi doldu"])
    _, ozet = rapor_uret(klasor)
    fazlar = {f.ad: f for f in ozet.fazlar}
    assert fazlar["Rölanti"].kanallar["devir"] == (pytest.approx(1000.0), pytest.approx(0.0))
    assert fazlar["Tam gaz"].kanallar["devir"] == (pytest.approx(2000.0), pytest.approx(0.0))
    assert fazlar["Rölanti"].sure_s == pytest.approx(5.0, abs=0.06)
    assert fazlar["Tam gaz"].sure_s == pytest.approx(2.0, abs=0.06)
    assert "Kararlı çalışma istatistikleri" in (klasor / "rapor.md").read_text(encoding="utf-8")
