import pytest

from jet_yardimci import AYAR_DOSYASI, varsayilan_ayarlar
from jetmotor.ayarlar import KANALLAR, MIN_ORNEKLEME_HZ, AyarHatasi, ayarlari_yukle


@pytest.fixture
def ayarlar():
    return varsayilan_ayarlar()


def _yaz(tmp_path, metin, kodlama="utf-8"):
    yol = tmp_path / "ayarlar.toml"
    yol.write_text(metin, encoding=kodlama)
    return yol


def _degistir(tmp_path, eski, yeni):
    metin = AYAR_DOSYASI.read_text(encoding="utf-8")
    assert eski in metin, eski
    return _yaz(tmp_path, metin.replace(eski, yeni, 1))


def test_varsayilan_dosya_gecerli(ayarlar):
    assert set(ayarlar.kanallar) == set(KANALLAR)
    assert ayarlar.test.ornekleme_hz >= MIN_ORNEKLEME_HZ
    for ka in ayarlar.kanallar.values():
        assert ka.gecerli_min < ka.sinir - ka.histerezis < ka.sinir <= ka.gecerli_max


def test_komut_satiri_degisiklikleri():
    a = ayarlari_yukle(AYAR_DOSYASI, senaryo="sacma_deger", sure_s=40, ornekleme_hz=25)
    assert (a.senaryo.aktif, a.test.sure_s, a.test.ornekleme_hz) == ("sacma_deger", 40, 25)


def test_saniyede_10_ornekten_azi_reddedilir():
    with pytest.raises(AyarHatasi, match="en az 10"):
        ayarlari_yukle(AYAR_DOSYASI, ornekleme_hz=9)


def test_eksik_anahtar(tmp_path):
    yol = _degistir(tmp_path, "sinir = 750\n", "")
    with pytest.raises(AyarHatasi, match=r"\[kanallar\.egzoz_sicakligi\] 'sinir' eksik"):
        ayarlari_yukle(yol)


def test_yazim_hatali_anahtar(tmp_path):
    yol = _degistir(tmp_path, "histerezis = 10", "histerisis = 10")
    with pytest.raises(AyarHatasi, match="'histerezis' eksik \\('histerisis' yazım hatası olabilir\\)"):
        ayarlari_yukle(yol)


def test_fazladan_bilinmeyen_anahtar(tmp_path):
    yol = _degistir(tmp_path, "histerezis = 10\n", "histerezis = 10\nhisterezis_s = 3\n")
    with pytest.raises(AyarHatasi, match="bilinmeyen anahtar: histerezis_s"):
        ayarlari_yukle(yol)


def test_sinir_gecerli_araligin_disinda(tmp_path):
    yol = _degistir(tmp_path, "sinir = 155000", "sinir = 300000")
    with pytest.raises(AyarHatasi, match="geçerli aralığın"):
        ayarlari_yukle(yol)


def test_sayi_yerine_metin(tmp_path):
    yol = _degistir(tmp_path, "sinir = 110", 'sinir = "110"')
    with pytest.raises(AyarHatasi, match="'sinir' sayı olmalı"):
        ayarlari_yukle(yol)


def test_bilinmeyen_senaryo():
    with pytest.raises(AyarHatasi, match="'aktif' şunlardan biri"):
        ayarlari_yukle(AYAR_DOSYASI, senaryo="yok_boyle_bir_sey")


def test_ariza_test_bitince_baslayamaz():
    with pytest.raises(AyarHatasi, match="test süresinden kısa"):
        ayarlari_yukle(AYAR_DOSYASI, senaryo="asiri_sicaklik", sure_s=20)


def test_toml_sozdizimi_hatasi(tmp_path):
    with pytest.raises(AyarHatasi, match="sözdizimi"):
        ayarlari_yukle(_yaz(tmp_path, "[test\nsure_s = 1"))


def test_dosya_yok(tmp_path):
    with pytest.raises(AyarHatasi, match="bulunamadı"):
        ayarlari_yukle(tmp_path / "yok.toml")


def test_bom_ile_kaydedilmis_dosya(tmp_path):
    yol = _yaz(tmp_path, AYAR_DOSYASI.read_text(encoding="utf-8"), kodlama="utf-8-sig")
    assert ayarlari_yukle(yol).kanallar["devir"].sinir == 155000


def test_kritik_sinir_uyari_sinirindan_buyuk_olmali(tmp_path):
    yol = _degistir(tmp_path, "kritik_sinir = 850", "kritik_sinir = 700")
    with pytest.raises(AyarHatasi, match="'kritik_sinir' 'sinir'den büyük"):
        ayarlari_yukle(yol)


def test_alt_sinir_ust_sinira_cok_yakin_olamaz(tmp_path):
    yol = _degistir(tmp_path, "alt_sinir = 30000", "alt_sinir = 152000")
    with pytest.raises(AyarHatasi, match="'alt_sinir' ile 'sinir' arasında"):
        ayarlari_yukle(yol)


def test_kritik_ve_alt_sinir_istege_bagli(tmp_path):
    a = ayarlari_yukle(_degistir(tmp_path, "kritik_sinir = 125\n", ""))
    assert a.kanallar["itki"].kritik_sinir is None
    assert a.kanallar["egzoz_sicakligi"].alt_sinir is None
    assert a.kanallar["devir"].alt_sinir == 30000


def test_donma_suresi_iki_ornek_araligindan_kisa_olamaz(tmp_path):
    yol = _degistir(tmp_path, "donma_suresi_s = 1.0", "donma_suresi_s = 0.05")  # 20 Hz'te iki aralık 0,1 s
    with pytest.raises(AyarHatasi, match="'donma_suresi_s' en az"):
        ayarlari_yukle(yol)
