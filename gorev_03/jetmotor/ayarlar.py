"""Ayar dosyasını (TOML) okur ve doğrular.

Güvenlik sınırları kodda değil ``ayarlar.toml`` dosyasında tutulur. Dosya her
çalıştırmada baştan sona doğrulanır: eksik, bilinmeyen (yazım hatalı) ya da
tutarsız bir değer varsa program başlamadan anlaşılır bir hata verir.
"""

from __future__ import annotations

import difflib
import math
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SENARYOLAR = ("normal", "kisa_asim", "asiri_sicaklik", "kritik_sicaklik", "alev_sonmesi",
              "baglanti_kopmasi", "sacma_deger", "donmus_sensor")
MIN_ORNEKLEME_HZ = 10  # görev şartı: saniyede en az 10 örnek


@dataclass(frozen=True)
class KanalTanimi:
    anahtar: str   # kodda ve ayar dosyasında kullanılan ad
    ad: str        # ekranda görünen ad
    birim: str
    sutun: str     # CSV sütun adı
    basamak: int   # ekranda gösterilecek ondalık basamak


KANAL_TANIMLARI: tuple[KanalTanimi, ...] = (
    KanalTanimi("devir", "Devir", "rpm", "devir_rpm", 0),
    KanalTanimi("egzoz_sicakligi", "Egzoz sıcaklığı", "°C", "egzoz_sicakligi_c", 1),
    KanalTanimi("itki", "İtki", "N", "itki_n", 1),
    KanalTanimi("yakit_akisi", "Yakıt akışı", "ml/dk", "yakit_akisi_ml_dk", 1),
)
KANALLAR: tuple[str, ...] = tuple(k.anahtar for k in KANAL_TANIMLARI)


class AyarHatasi(ValueError):
    """Ayar dosyası okunamadı ya da geçersiz."""


@dataclass(frozen=True)
class KanalAyari:
    tanim: KanalTanimi
    sinir: float
    histerezis: float
    asim_suresi_s: float
    gecerli_min: float
    gecerli_max: float
    kritik_sinir: float | None = None   # aşıldığı anda acil durdurma
    alt_sinir: float | None = None      # motor bir kez üstüne çıktıktan sonra izlenen alt sınır

    @property
    def anahtar(self) -> str:
        return self.tanim.anahtar

    @property
    def ad(self) -> str:
        return self.tanim.ad

    @property
    def birim(self) -> str:
        return self.tanim.birim


@dataclass(frozen=True)
class TestAyari:
    sure_s: float
    ornekleme_hz: float
    mandal_sonrasi_kayit_s: float
    cikti_klasoru: str


@dataclass(frozen=True)
class SensorAyari:
    baglanti_zaman_asimi_s: float
    ardisik_gecersiz_esigi: int
    donma_suresi_s: float


@dataclass(frozen=True)
class SenaryoAyari:
    aktif: str
    ariza_baslangic_s: float
    kisa_asim_genlik_c: float
    kisa_asim_sure_s: float
    asiri_sicaklik_artis_c_s: float
    kritik_sicaklik_genlik_c: float
    kopma_suresi_s: float
    sacma_deger_suresi_s: float


@dataclass(frozen=True)
class SimulatorAyari:
    tohum: int | None
    devir_rolanti: float
    devir_maks: float
    itki_maks_n: float
    yakit_rolanti_ml_dk: float
    yakit_maks_ml_dk: float
    egt_ortam_c: float
    egt_rolanti_c: float
    egt_maks_c: float
    devir_zaman_sabiti_s: float
    egt_zaman_sabiti_s: float
    egt_soguma_zaman_sabiti_s: float
    gaz_profili: tuple[tuple[float, float], ...]
    gurultu: dict[str, float]


@dataclass(frozen=True)
class RaporAyari:
    kararli_bekleme_s: float


@dataclass(frozen=True)
class GrafikAyari:
    pencere_s: float
    yenileme_ms: int


@dataclass(frozen=True)
class Ayarlar:
    kaynak: Path
    test: TestAyari
    sensor: SensorAyari
    kanallar: dict[str, KanalAyari]
    senaryo: SenaryoAyari
    simulator: SimulatorAyari
    rapor: RaporAyari
    grafik: GrafikAyari


_YOK = object()


class _Tablo:
    """Bir TOML tablosundan tip denetimli okuma; okunmayan (bilinmeyen) anahtarları yakalar."""

    def __init__(self, veri: Any, ad: str, dosya: str):
        self._ad = ad
        self._dosya = dosya
        if not isinstance(veri, dict):
            raise self.hata("bir tablo olmalı")
        self._veri = veri
        self._okunan: set[str] = set()

    def hata(self, mesaj: str) -> AyarHatasi:
        yer = f"[{self._ad}] " if self._ad else ""
        return AyarHatasi(f"{self._dosya}: {yer}{mesaj}")

    def kontrol(self, kosul: bool, mesaj: str) -> None:
        if not kosul:
            raise self.hata(mesaj)

    def _al(self, anahtar: str, varsayilan: Any = _YOK) -> Any:
        self._okunan.add(anahtar)
        if anahtar in self._veri:
            return self._veri[anahtar]
        if varsayilan is _YOK:
            benzer = difflib.get_close_matches(anahtar, [str(k) for k in self._veri], n=1)
            ipucu = f" ('{benzer[0]}' yazım hatası olabilir)" if benzer else ""
            raise self.hata(f"'{anahtar}' eksik{ipucu}")
        return varsayilan

    def sayi(self, anahtar: str) -> float:
        d = self._al(anahtar)
        if isinstance(d, bool) or not isinstance(d, (int, float)) or not math.isfinite(d):
            raise self.hata(f"'{anahtar}' sayı olmalı (okunan: {d!r})")
        return float(d)

    def secimli_sayi(self, anahtar: str) -> float | None:
        """Yazılmamışsa None döndüren sayı."""
        self._okunan.add(anahtar)
        return self.sayi(anahtar) if anahtar in self._veri else None

    def tamsayi(self, anahtar: str, varsayilan: Any = _YOK) -> int | None:
        d = self._al(anahtar, varsayilan)
        if d is None and varsayilan is None:
            return None
        if isinstance(d, bool) or not isinstance(d, int):
            raise self.hata(f"'{anahtar}' tamsayı olmalı (okunan: {d!r})")
        return d

    def metin(self, anahtar: str) -> str:
        d = self._al(anahtar)
        if not isinstance(d, str) or not d:
            raise self.hata(f"'{anahtar}' boş olmayan bir metin olmalı (okunan: {d!r})")
        return d

    def liste(self, anahtar: str) -> list:
        d = self._al(anahtar)
        if not isinstance(d, list):
            raise self.hata(f"'{anahtar}' bir liste olmalı (okunan: {d!r})")
        return d

    def tablo(self, anahtar: str) -> _Tablo:
        ad = f"{self._ad}.{anahtar}" if self._ad else anahtar
        return _Tablo(self._al(anahtar), ad, self._dosya)

    def anahtarlar(self) -> list[str]:
        return list(self._veri)

    def bitir(self) -> None:
        bilinmeyen = sorted(set(self._veri) - self._okunan)
        if bilinmeyen:
            gecerli = ", ".join(sorted(self._okunan))
            raise self.hata(f"bilinmeyen anahtar: {', '.join(bilinmeyen)} "
                            f"(yazım hatası olabilir; geçerli anahtarlar: {gecerli})")


def ayarlari_yukle(yol: str | Path, *, senaryo: str | None = None, sure_s: float | None = None,
                   ornekleme_hz: float | None = None) -> Ayarlar:
    """Ayar dosyasını okur, komut satırı değişikliklerini uygular ve doğrular."""
    yol = Path(yol)
    try:
        metin = yol.read_text(encoding="utf-8-sig")  # Not Defteri'nin eklediği BOM sorun çıkarmasın
    except FileNotFoundError:
        raise AyarHatasi(f"ayar dosyası bulunamadı: {yol}") from None
    except OSError as exc:
        raise AyarHatasi(f"ayar dosyası okunamadı: {yol}: {exc}") from exc
    try:
        ham = tomllib.loads(metin)
    except tomllib.TOMLDecodeError as exc:
        raise AyarHatasi(f"{yol.name}: TOML sözdizimi hatası: {exc}") from exc

    if senaryo is not None:
        ham.setdefault("senaryo", {})["aktif"] = senaryo
    if sure_s is not None:
        ham.setdefault("test", {})["sure_s"] = sure_s
    if ornekleme_hz is not None:
        ham.setdefault("test", {})["ornekleme_hz"] = ornekleme_hz
    return _ayristir(ham, yol)


def _ayristir(ham: dict, kaynak: Path) -> Ayarlar:
    kok = _Tablo(ham, "", kaynak.name)

    t = kok.tablo("test")
    test = TestAyari(
        sure_s=t.sayi("sure_s"),
        ornekleme_hz=t.sayi("ornekleme_hz"),
        mandal_sonrasi_kayit_s=t.sayi("mandal_sonrasi_kayit_s"),
        cikti_klasoru=t.metin("cikti_klasoru"),
    )
    t.kontrol(test.sure_s > 0, "'sure_s' sıfırdan büyük olmalı")
    t.kontrol(test.ornekleme_hz >= MIN_ORNEKLEME_HZ,
              f"'ornekleme_hz' en az {MIN_ORNEKLEME_HZ} olmalı (saniyede en az {MIN_ORNEKLEME_HZ} örnek "
              f"şartı); okunan: {test.ornekleme_hz:g}")
    t.kontrol(test.ornekleme_hz <= 1000, "'ornekleme_hz' en fazla 1000 olabilir")
    t.kontrol(test.mandal_sonrasi_kayit_s >= 0, "'mandal_sonrasi_kayit_s' eksi olamaz")
    t.bitir()

    s = kok.tablo("sensor")
    sensor = SensorAyari(
        baglanti_zaman_asimi_s=s.sayi("baglanti_zaman_asimi_s"),
        ardisik_gecersiz_esigi=s.tamsayi("ardisik_gecersiz_esigi"),
        donma_suresi_s=s.sayi("donma_suresi_s"),
    )
    periyot = 1.0 / test.ornekleme_hz
    s.kontrol(sensor.baglanti_zaman_asimi_s >= 2 * periyot,
              f"'baglanti_zaman_asimi_s' en az iki örnek aralığı ({2 * periyot:g} s) olmalı; "
              "yoksa normal gecikmeler bile bağlantı kopması sayılır")
    s.kontrol(sensor.ardisik_gecersiz_esigi >= 1, "'ardisik_gecersiz_esigi' en az 1 olmalı")
    s.kontrol(sensor.donma_suresi_s >= 2 * periyot,
              f"'donma_suresi_s' en az iki örnek aralığı ({2 * periyot:g} s) olmalı")
    s.bitir()

    kt = kok.tablo("kanallar")
    bilinmeyen = sorted(set(kt.anahtarlar()) - set(KANALLAR))
    kt.kontrol(not bilinmeyen, f"bilinmeyen kanal: {', '.join(bilinmeyen)} (geçerli: {', '.join(KANALLAR)})")
    kanallar: dict[str, KanalAyari] = {}
    for tanim in KANAL_TANIMLARI:
        k = kt.tablo(tanim.anahtar)
        ka = KanalAyari(
            tanim=tanim,
            sinir=k.sayi("sinir"),
            histerezis=k.sayi("histerezis"),
            asim_suresi_s=k.sayi("asim_suresi_s"),
            gecerli_min=k.sayi("gecerli_min"),
            gecerli_max=k.sayi("gecerli_max"),
            kritik_sinir=k.secimli_sayi("kritik_sinir"),
            alt_sinir=k.secimli_sayi("alt_sinir"),
        )
        k.kontrol(ka.gecerli_min < ka.gecerli_max, "'gecerli_min' 'gecerli_max'tan küçük olmalı")
        k.kontrol(ka.gecerli_min < ka.sinir <= ka.gecerli_max,
                  "'sinir' geçerli aralığın (gecerli_min, gecerli_max] içinde olmalı")
        k.kontrol(0 <= ka.histerezis < ka.sinir - ka.gecerli_min,
                  "'histerezis' eksi olamaz ve sınırı geçerli aralığın altına indirmemeli")
        k.kontrol(ka.asim_suresi_s >= 0, "'asim_suresi_s' eksi olamaz")
        if ka.kritik_sinir is not None:
            k.kontrol(ka.sinir < ka.kritik_sinir <= ka.gecerli_max,
                      "'kritik_sinir' 'sinir'den büyük, 'gecerli_max'tan büyük olmamalı")
        if ka.alt_sinir is not None:
            k.kontrol(ka.gecerli_min < ka.alt_sinir, "'alt_sinir' 'gecerli_min'den büyük olmalı")
            k.kontrol(ka.alt_sinir + ka.histerezis < ka.sinir - ka.histerezis,
                      "'alt_sinir' ile 'sinir' arasında iki histerezis payından fazla boşluk olmalı")
        k.bitir()
        kanallar[tanim.anahtar] = ka
    kt.bitir()

    sn = kok.tablo("senaryo")
    senaryo = SenaryoAyari(
        aktif=sn.metin("aktif"),
        ariza_baslangic_s=sn.sayi("ariza_baslangic_s"),
        kisa_asim_genlik_c=sn.sayi("kisa_asim_genlik_c"),
        kisa_asim_sure_s=sn.sayi("kisa_asim_sure_s"),
        asiri_sicaklik_artis_c_s=sn.sayi("asiri_sicaklik_artis_c_s"),
        kritik_sicaklik_genlik_c=sn.sayi("kritik_sicaklik_genlik_c"),
        kopma_suresi_s=sn.sayi("kopma_suresi_s"),
        sacma_deger_suresi_s=sn.sayi("sacma_deger_suresi_s"),
    )
    sn.kontrol(senaryo.aktif in SENARYOLAR,
               f"'aktif' şunlardan biri olmalı: {', '.join(SENARYOLAR)} (okunan: {senaryo.aktif!r})")
    sn.kontrol(senaryo.ariza_baslangic_s >= 0, "'ariza_baslangic_s' eksi olamaz")
    if senaryo.aktif != "normal":
        sn.kontrol(senaryo.ariza_baslangic_s < test.sure_s,
                   f"arıza t = {senaryo.ariza_baslangic_s:g} s'de başlıyor ama test {test.sure_s:g} s sürüyor; "
                   "'ariza_baslangic_s' test süresinden kısa olmalı")
    for anahtar in ("kisa_asim_genlik_c", "kisa_asim_sure_s", "asiri_sicaklik_artis_c_s",
                    "kritik_sicaklik_genlik_c", "kopma_suresi_s", "sacma_deger_suresi_s"):
        sn.kontrol(getattr(senaryo, anahtar) > 0, f"'{anahtar}' sıfırdan büyük olmalı")
    sn.bitir()

    sm = kok.tablo("simulator")
    profil_ham = sm.liste("gaz_profili")
    gt = sm.tablo("gurultu")
    simulator = SimulatorAyari(
        tohum=sm.tamsayi("tohum", None),
        devir_rolanti=sm.sayi("devir_rolanti"),
        devir_maks=sm.sayi("devir_maks"),
        itki_maks_n=sm.sayi("itki_maks_n"),
        yakit_rolanti_ml_dk=sm.sayi("yakit_rolanti_ml_dk"),
        yakit_maks_ml_dk=sm.sayi("yakit_maks_ml_dk"),
        egt_ortam_c=sm.sayi("egt_ortam_c"),
        egt_rolanti_c=sm.sayi("egt_rolanti_c"),
        egt_maks_c=sm.sayi("egt_maks_c"),
        devir_zaman_sabiti_s=sm.sayi("devir_zaman_sabiti_s"),
        egt_zaman_sabiti_s=sm.sayi("egt_zaman_sabiti_s"),
        egt_soguma_zaman_sabiti_s=sm.sayi("egt_soguma_zaman_sabiti_s"),
        gaz_profili=_gaz_profili(sm, profil_ham),
        gurultu={k: gt.sayi(k) for k in KANALLAR},
    )
    sm.kontrol(0 < simulator.devir_rolanti < simulator.devir_maks, "0 < devir_rolanti < devir_maks olmalı")
    sm.kontrol(0 < simulator.yakit_rolanti_ml_dk < simulator.yakit_maks_ml_dk,
               "0 < yakit_rolanti_ml_dk < yakit_maks_ml_dk olmalı")
    sm.kontrol(simulator.egt_ortam_c < simulator.egt_rolanti_c < simulator.egt_maks_c,
               "egt_ortam_c < egt_rolanti_c < egt_maks_c olmalı")
    sm.kontrol(simulator.itki_maks_n > 0, "'itki_maks_n' sıfırdan büyük olmalı")
    for anahtar in ("devir_zaman_sabiti_s", "egt_zaman_sabiti_s", "egt_soguma_zaman_sabiti_s"):
        sm.kontrol(getattr(simulator, anahtar) > 0, f"'{anahtar}' sıfırdan büyük olmalı")
    gt.kontrol(all(v >= 0 for v in simulator.gurultu.values()), "gürültü değerleri eksi olamaz")
    gt.bitir()
    sm.bitir()

    r = kok.tablo("rapor")
    rapor = RaporAyari(kararli_bekleme_s=r.sayi("kararli_bekleme_s"))
    r.kontrol(rapor.kararli_bekleme_s >= 0, "'kararli_bekleme_s' eksi olamaz")
    r.bitir()

    g = kok.tablo("grafik")
    grafik = GrafikAyari(pencere_s=g.sayi("pencere_s"), yenileme_ms=g.tamsayi("yenileme_ms"))
    g.kontrol(grafik.pencere_s > 0, "'pencere_s' sıfırdan büyük olmalı")
    g.kontrol(20 <= grafik.yenileme_ms <= 2000, "'yenileme_ms' 20 ile 2000 arasında olmalı")
    g.bitir()

    kok.bitir()
    return Ayarlar(kaynak=kaynak, test=test, sensor=sensor, kanallar=kanallar,
                   senaryo=senaryo, simulator=simulator, rapor=rapor, grafik=grafik)


def _gaz_profili(tablo: _Tablo, ham: list) -> tuple[tuple[float, float], ...]:
    noktalar: list[tuple[float, float]] = []
    for nokta in ham:
        gecerli = (isinstance(nokta, list) and len(nokta) == 2
                   and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in nokta))
        tablo.kontrol(gecerli, f"'gaz_profili' elemanları [zaman_s, gaz_yuzde] olmalı (okunan: {nokta!r})")
        t, gaz = float(nokta[0]), float(nokta[1])
        tablo.kontrol(0 <= gaz <= 100, f"'gaz_profili' gaz yüzdesi 0-100 arasında olmalı (okunan: {gaz:g})")
        noktalar.append((t, gaz))
    tablo.kontrol(len(noktalar) >= 1, "'gaz_profili' en az bir nokta içermeli")
    tablo.kontrol(noktalar[0][0] == 0, "'gaz_profili' t = 0 ile başlamalı")
    tablo.kontrol(all(b[0] > a[0] for a, b in zip(noktalar, noktalar[1:])),
                  "'gaz_profili' zamanları artan sırada olmalı")
    return tuple(noktalar)
