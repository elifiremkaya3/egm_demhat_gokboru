"""Görev 3 — Jet motoru veri toplama ve güvenlik izleme: komut satırı arayüzü.

Kullanım (deponun kök dizininden)
---------------------------------
    python gorev_03/main.py                            # canlı grafik, ayarlar.toml'daki senaryo
    python gorev_03/main.py --senaryo asiri_sicaklik   # EGT yükselir -> uyarı -> acil durdurma
    python gorev_03/main.py --grafiksiz --sure 30      # pencere açmadan çalıştır
    python gorev_03/main.py --rapor gorev_03/kayitlar/<test_klasoru>   # raporu yeniden üret

Canlı pencere HAZIR durumunda açılır; test BAŞLAT düğmesine (ya da Enter'a) basınca başlar.
--grafiksiz modda test hemen başlar.

Çıkış kodu: 0 test normal bitti ya da hiç başlatılmadı, 1 acil durdurma veya güvenli duruma
geçildi, 2 ayar / girdi hatası, 3 beklenmeyen hata.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

from jetmotor.ayarlar import SENARYOLAR, AyarHatasi, ayarlari_yukle
from jetmotor.kayit import kayit_klasoru_olustur
from jetmotor.toplayici import TestOturumu, VeriToplayici, baslik_metni

ROOT = Path(__file__).resolve().parent
EKRANSIZ_ARKA_UCLAR = {"agg", "pdf", "ps", "svg", "pgf", "cairo", "template"}


def komut_satiri() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Jet motoru test düzeneği: veri toplama ve güvenlik izleme")
    p.add_argument("--ayar", default=str(ROOT / "ayarlar.toml"),
                   help="Ayar dosyası (varsayılan: gorev_03/ayarlar.toml)")
    p.add_argument("--senaryo", choices=SENARYOLAR, help="Ayar dosyasındaki senaryoyu geçersiz kılar")
    p.add_argument("--sure", type=float, help="Test süresi, s (ayar dosyasındakini geçersiz kılar)")
    p.add_argument("--hz", type=float, help="Örnekleme hızı, Hz; en az 10 (ayar dosyasındakini geçersiz kılar)")
    p.add_argument("--grafiksiz", action="store_true", help="Canlı grafik penceresi açmadan çalıştır")
    p.add_argument("--cikti",
                   help="Kayıt klasörlerinin oluşturulacağı yer (varsayılan: ayar dosyasındaki cikti_klasoru)")
    p.add_argument("--rapor", metavar="KLASOR", help="Yeni test yapmadan kayıtlı bir testin raporunu yeniden üret")
    return p


def _raporla(klasor: Path) -> int:
    from jetmotor.rapor import konsol_ozeti, rapor_uret

    rapor_yolu, ozet = rapor_uret(klasor)
    print(konsol_ozeti(ozet))
    print(f"Rapor: {rapor_yolu}")
    return 1 if ozet.mandal is not None else 0


def _cikti_kodlamasini_guvenle() -> None:
    """Çıktı bir dosyaya ya da CI günlüğüne yönlendirildiğinde Windows'un yerel kod sayfası Türkçe bir
    karakteri yazamazsa program çökmesin; o karakter '?' olarak yazılsın."""
    for akis in (sys.stdout, sys.stderr):
        if hasattr(akis, "reconfigure"):
            akis.reconfigure(errors="replace")


def main(argv: list[str] | None = None) -> int:
    _cikti_kodlamasini_guvenle()
    args = komut_satiri().parse_args(argv)

    if args.rapor:
        klasor = Path(args.rapor)
        if not (klasor / "veri.csv").exists():
            print(f"Hata: {klasor} bir test kayıt klasörü değil (veri.csv yok)", file=sys.stderr)
            return 2
        try:
            return _raporla(klasor)
        except AyarHatasi as exc:
            print(f"Ayar hatası: {exc}", file=sys.stderr)
            return 2

    istenen = {"senaryo": args.senaryo, "sure_s": args.sure, "ornekleme_hz": args.hz}
    degisiklikler = {k: v for k, v in istenen.items() if v is not None}
    try:
        ayarlar = ayarlari_yukle(args.ayar, **degisiklikler)
    except AyarHatasi as exc:
        print(f"Ayar hatası: {exc}", file=sys.stderr)
        return 2

    grafikli = not args.grafiksiz
    if grafikli:
        import matplotlib

        if matplotlib.get_backend().lower() in EKRANSIZ_ARKA_UCLAR:
            print("Uyarı: pencere açılamıyor (matplotlib etkileşimli arka ucu yok; tkinter kurulu mu?). "
                  "Grafiksiz çalışılıyor.")
            grafikli = False

    cikti = Path(args.cikti) if args.cikti else Path(ayarlar.test.cikti_klasoru)
    if not cikti.is_absolute() and not args.cikti:
        cikti = ROOT / cikti
    if grafikli:
        from jetmotor.canli_grafik import canli_izle

        oturum = TestOturumu(ayarlar, cikti, degisiklikler)
        print("Pencere açıldı. Testi başlatmak için BAŞLAT'a (ya da Enter'a) basın.")
        canli_izle(ayarlar, oturum)  # pencere kapanana kadar bekler
        oturum.durdur()
        oturum.bekle(zaman_asimi_s=10)
        if not oturum.basladi:
            print("Test başlatılmadı; kayıt oluşturulmadı.")
            return 0
        toplayici, klasor = oturum.toplayici, oturum.klasor
    else:
        baslangic = datetime.now()
        klasor = kayit_klasoru_olustur(ayarlar, cikti, degisiklikler, baslangic)
        print(baslik_metni(ayarlar, klasor))
        toplayici = VeriToplayici(ayarlar, klasor, baslangic)
        toplayici.calistir_guvenli()

    if toplayici.hata is not None:
        print(f"Beklenmeyen hata: {toplayici.hata}", file=sys.stderr)
        return 3
    return _raporla(klasor)


if __name__ == "__main__":
    sys.exit(main())
