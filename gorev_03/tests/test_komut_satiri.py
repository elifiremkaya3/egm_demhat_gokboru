"""main.py komut satırı: çıkış kodları ve rapor yeniden üretimi."""

import shutil

from jet_yardimci import main_modulu


def test_saniyede_10_ornekten_az_istenirse_cikis_kodu_2(capsys):
    assert main_modulu().main(["--grafiksiz", "--hz", "5"]) == 2
    assert "en az 10" in capsys.readouterr().err


def test_bozuk_ayar_dosyasi_cikis_kodu_2(tmp_path, capsys):
    bozuk = tmp_path / "bozuk.toml"
    bozuk.write_text("[test]\nsure_s = 5\n", encoding="utf-8")
    assert main_modulu().main(["--grafiksiz", "--ayar", str(bozuk)]) == 2
    assert "Ayar hatası" in capsys.readouterr().err


def test_kayit_klasoru_olmayan_yer_icin_rapor_reddedilir(tmp_path):
    assert main_modulu().main(["--rapor", str(tmp_path)]) == 2


def test_grafiksiz_kisa_test_ve_rapor_yeniden_uretimi(tmp_path, capsys):
    m = main_modulu()
    assert m.main(["--grafiksiz", "--sure", "1.5", "--cikti", str(tmp_path)]) == 0  # normal bitti
    klasor = next(tmp_path.iterdir())
    for ad in ("veri.csv", "olaylar.csv", "ayarlar.toml", "test_bilgisi.json", "rapor.md", "grafik.png"):
        assert (klasor / ad).exists(), ad
    (klasor / "rapor.md").unlink()
    shutil.move(klasor, tmp_path / "tasindi")  # rapor yalnız klasördeki dosyalardan üretilir
    assert m.main(["--rapor", str(tmp_path / "tasindi")]) == 0
    assert (tmp_path / "tasindi" / "rapor.md").exists()
    assert "Son durum: NORMAL" in capsys.readouterr().out
