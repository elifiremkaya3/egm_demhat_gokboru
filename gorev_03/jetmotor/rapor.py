"""Kaydedilen test verisinden özet rapor (``rapor.md`` + ``grafik.png``).

Rapor yalnızca test klasöründeki dosyalardan (veri.csv, olaylar.csv, ayarlar.toml
kopyası, test_bilgisi.json) üretilir; bu yüzden test bittikten sonra istenildiği
zaman yeniden üretilebilir::

    python main.py --rapor kayitlar/<test_klasoru>

İstatistiklere yalnızca geçerli örnekler girer; saçma ya da donmuş değerler ham hâliyle
veri.csv'de durur ama ortalamayı bozmaz.

Tüm testin ortalaması rölanti, ivmelenme ve duruşu karıştırır. Bu yüzden rapor ayrıca
"kararlı bölge" istatistiği verir: gaz komutu rölantide ya da tam gazda en az
``kararli_bekleme_s`` kadar sabit kaldıktan sonra devirin de oturduğu örnekler
(ayrıntı: ``kararli_isaretleri``).
"""

from __future__ import annotations

import csv
import json
import math
import statistics
from dataclasses import dataclass
from pathlib import Path

from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from .ayarlar import KANAL_TANIMLARI, KANALLAR, Ayarlar, KanalAyari, ayarlari_yukle
from .bicim import sayi
from .izleme import MANDAL_OLAYLARI, Durum, OlayTipi
from .kayit import AYAR_KOPYASI, BILGI_DOSYASI, CSV_KODLAMA, OLAY_DOSYASI, VERI_DOSYASI

RAPOR_DOSYASI = "rapor.md"
GRAFIK_DOSYASI = "grafik.png"
EN_FAZLA_OLAY_SATIRI = 200
FAZLAR = ("Rölanti", "Tam gaz")
KARARLI_REFERANS_S = 1.0     # kararlı bölümün devir referansı ilk bu kadar saniyeden alınır
KARARLI_BANT_ORANI = 0.02    # devir referansın ±%2'si içinde kalmalı ...
KARARLI_BANT_SIGMA = 5.0     # ... ya da referans gürültüsünün 5 katı içinde (hangisi genişse)

UYARI_RENGI = "#ffb74d"
MANDAL_RENGI = {Durum.ACIL_DURDURMA.value: "#ef9a9a", Durum.GUVENLI_DURUM.value: "#ce93d8"}
BOSLUK_RENGI = "#bdbdbd"
KARARLI_RENGI = "#a5d6a7"
KRITIK_RENGI = "#4a0000"
ALT_SINIR_RENGI = "#ef6c00"
MANDAL_OLAY_ADLARI = frozenset(t.value for t in MANDAL_OLAYLARI)


@dataclass(frozen=True)
class Ornek:
    t_s: float
    gaz_yuzde: float
    yakit_kesik: bool
    degerler: dict[str, float]
    gecersiz: frozenset[str]
    durum: str


@dataclass(frozen=True)
class OlayKaydi:
    t_s: float
    olay: str
    kanal: str
    deger: float | None
    sinir: float | None
    durum: str
    aciklama: str


@dataclass(frozen=True)
class KanalOzeti:
    anahtar: str
    ad: str
    birim: str
    basamak: int
    gecerli_ornek: int
    en_yuksek: float | None
    ortalama: float | None
    std: float | None
    ayar: KanalAyari
    asim_sayisi: int
    asim_suresi_s: float


@dataclass(frozen=True)
class FazOzeti:
    ad: str
    sure_s: float
    ornek_sayisi: int
    kanallar: dict[str, tuple[float | None, float | None]]   # kanal -> (ortalama, std)


@dataclass(frozen=True)
class TestOzeti:
    klasor: Path
    senaryo: str
    baslangic: str
    kayit_suresi_s: float
    ornek_sayisi: int
    gecersiz_ornek_sayisi: int
    hz_ayar: float
    hz_olculen: float | None
    en_uzun_bosluk_s: float
    en_uzun_bosluk_t_s: float
    son_durum: str
    mandal: OlayKaydi | None
    bitis_sebebi: str
    kanallar: list[KanalOzeti]
    fazlar: list[FazOzeti]
    kararli_bekleme_s: float


def _sayi_oku(metin: str) -> float | None:
    return float(metin) if metin != "" else None


def kayitlari_oku(klasor: Path) -> tuple[list[Ornek], list[OlayKaydi]]:
    sutunlar = {k.anahtar: k.sutun for k in KANAL_TANIMLARI}
    with open(klasor / VERI_DOSYASI, newline="", encoding=CSV_KODLAMA) as f:
        ornekler = [
            Ornek(
                t_s=float(s["t_s"]),
                gaz_yuzde=float(s["gaz_komutu_yuzde"]),
                yakit_kesik=s["yakit_kesik"] == "1",
                degerler={k: float(s[sutun]) if s[sutun] != "" else math.nan for k, sutun in sutunlar.items()},
                gecersiz=frozenset(x for x in s["gecersiz_kanallar"].split(";") if x),
                durum=s["durum"],
            )
            for s in csv.DictReader(f)
        ]
    with open(klasor / OLAY_DOSYASI, newline="", encoding=CSV_KODLAMA) as f:
        olaylar = [
            OlayKaydi(float(s["t_s"]), s["olay"], s["kanal"], _sayi_oku(s["deger"]), _sayi_oku(s["sinir"]),
                      s["durum"], s["aciklama"])
            for s in csv.DictReader(f)
        ]
    return ornekler, olaylar


def _bilgi_oku(klasor: Path) -> dict:
    yol = klasor / BILGI_DOSYASI
    return json.loads(yol.read_text(encoding="utf-8")) if yol.exists() else {}


def _gecerli(ornekler: list[Ornek], kanal: str) -> list[float]:
    return [o.degerler[kanal] for o in ornekler if kanal not in o.gecersiz and math.isfinite(o.degerler[kanal])]


def _ort_std(degerler: list[float]) -> tuple[float | None, float | None]:
    ort = statistics.fmean(degerler) if degerler else None
    std = statistics.stdev(degerler) if len(degerler) >= 2 else None
    return ort, std


def faz_adi(o: Ornek) -> str | None:
    """Gaz komutuna göre bölge: rölanti, tam gaz ya da (geçiş / duruş için) None."""
    if o.yakit_kesik:
        return None
    if o.gaz_yuzde <= 0.0:
        return "Rölanti"
    if o.gaz_yuzde >= 100.0:
        return "Tam gaz"
    return None


def kararli_isaretleri(ornekler: list[Ornek], bekleme_s: float) -> list[str | None]:
    """Her örnek için kararlı bölge adı, kararlı değilse None.

    Bir örnek iki koşulu birlikte sağlarsa kararlıdır:
    1. Gaz komutu (rölanti ya da tam gaz) en az ``bekleme_s`` boyunca sabit.
    2. Devir, o bölümün ilk ``KARARLI_REFERANS_S`` saniyesindeki ortalamasının bandında:
       ±%2 ya da referans gürültüsünün 5 katı (hangisi genişse). Devir banttan çıkarsa
       (ör. alev söndü, motor yavaşlıyor) bölümün kalanı kararlı sayılmaz.
    """
    sonuc: list[str | None] = [None] * len(ornekler)
    i = 0
    while i < len(ornekler):
        faz, baslangic = faz_adi(ornekler[i]), ornekler[i].t_s
        j = i
        while j < len(ornekler) and faz_adi(ornekler[j]) == faz:
            j += 1  # [i, j) aynı komut bölümü
        if faz is not None:
            adaylar = [k for k in range(i, j) if ornekler[k].t_s - baslangic >= bekleme_s]
            _kararli_bolum(ornekler, adaylar, faz, sonuc)
        i = j
    return sonuc


def _kararli_bolum(ornekler: list[Ornek], adaylar: list[int], faz: str, sonuc: list[str | None]) -> None:
    if not adaylar:
        return
    t0 = ornekler[adaylar[0]].t_s
    referans = [ornekler[k].degerler["devir"] for k in adaylar
                if ornekler[k].t_s - t0 < KARARLI_REFERANS_S and "devir" not in ornekler[k].gecersiz]
    if len(referans) < 2:
        return
    ort, std = statistics.fmean(referans), statistics.stdev(referans)
    bant = max(KARARLI_BANT_ORANI * ort, KARARLI_BANT_SIGMA * std)
    for k in adaylar:
        o = ornekler[k]
        if "devir" not in o.gecersiz and abs(o.degerler["devir"] - ort) > bant:
            return  # motor bu bölümde kararlılığını kaybetti
        sonuc[k] = faz


def _asim_sureleri(olaylar: list[OlayKaydi], son_t: float) -> dict[str, float]:
    """SINIR_ASIMI ile aynı kanalın SINIR_NORMALE_DONDU olayı arası; kapanmayan aşım test sonuna kadar."""
    sureler = dict.fromkeys(KANALLAR, 0.0)
    acik: dict[str, float] = {}
    for o in olaylar:
        if o.olay == OlayTipi.SINIR_ASIMI.value and o.kanal not in acik:
            acik[o.kanal] = o.t_s
        elif o.olay == OlayTipi.SINIR_NORMALE_DONDU.value and o.kanal in acik:
            sureler[o.kanal] += o.t_s - acik.pop(o.kanal)
    for kanal, t in acik.items():
        sureler[kanal] += max(0.0, son_t - t)
    return sureler


def ozet_hesapla(klasor: Path, ayarlar: Ayarlar, bilgi: dict, ornekler: list[Ornek],
                 olaylar: list[OlayKaydi]) -> TestOzeti:
    hz = ayarlar.test.ornekleme_hz
    zamanlar = [o.t_s for o in ornekler]
    araliklar = [b - a for a, b in zip(zamanlar, zamanlar[1:])]
    medyan = statistics.median(araliklar) if araliklar else 0.0
    hz_olculen = 1.0 / medyan if medyan > 0 else None
    if araliklar:
        i = max(range(len(araliklar)), key=araliklar.__getitem__)
        en_uzun_bosluk, en_uzun_bosluk_t = araliklar[i], zamanlar[i]
    else:
        en_uzun_bosluk, en_uzun_bosluk_t = 0.0, 0.0
    bitis = next((o for o in reversed(olaylar) if o.olay == OlayTipi.TEST_BITTI.value), None)
    kayit_suresi = bitis.t_s if bitis else (zamanlar[-1] if zamanlar else 0.0)
    asim_sureleri = _asim_sureleri(olaylar, kayit_suresi)

    kanallar = []
    for kanal in KANALLAR:
        ka = ayarlar.kanallar[kanal]
        gecerli = _gecerli(ornekler, kanal)
        ort, std = _ort_std(gecerli)
        kanallar.append(KanalOzeti(
            anahtar=kanal, ad=ka.ad, birim=ka.birim, basamak=ka.tanim.basamak,
            gecerli_ornek=len(gecerli), en_yuksek=max(gecerli) if gecerli else None, ortalama=ort, std=std,
            ayar=ka,
            asim_sayisi=sum(1 for o in olaylar if o.olay == OlayTipi.SINIR_ASIMI.value and o.kanal == kanal),
            asim_suresi_s=asim_sureleri[kanal],
        ))

    # Kararlı bölgeler: her örneğe bir sonraki örneğe kadarki süre yazılır (veri boşluğu sayılmaz).
    bekleme = ayarlar.rapor.kararli_bekleme_s
    isaretler = kararli_isaretleri(ornekler, bekleme)
    sureler = [min(d, 2.0 / hz) for d in araliklar] + ([1.0 / hz] if ornekler else [])
    fazlar = []
    for ad in FAZLAR:
        secilen = [o for o, f in zip(ornekler, isaretler) if f == ad]
        if secilen:
            fazlar.append(FazOzeti(
                ad=ad, sure_s=sum(d for d, f in zip(sureler, isaretler) if f == ad), ornek_sayisi=len(secilen),
                kanallar={k: _ort_std(_gecerli(secilen, k)) for k in KANALLAR}))

    mandal = next((o for o in olaylar if o.olay in MANDAL_OLAY_ADLARI), None)
    son_durum = bitis.durum if bitis else (ornekler[-1].durum if ornekler else Durum.NORMAL.value)
    return TestOzeti(
        klasor=klasor,
        senaryo=bilgi.get("senaryo", ayarlar.senaryo.aktif),
        baslangic=bilgi.get("baslangic", "—").replace("T", " "),
        kayit_suresi_s=kayit_suresi,
        ornek_sayisi=len(ornekler),
        gecersiz_ornek_sayisi=sum(1 for o in ornekler if o.gecersiz),
        hz_ayar=hz,
        hz_olculen=hz_olculen,
        en_uzun_bosluk_s=en_uzun_bosluk,
        en_uzun_bosluk_t_s=en_uzun_bosluk_t,
        son_durum=son_durum,
        mandal=mandal,
        bitis_sebebi=bitis.aciklama if bitis else "—",
        kanallar=kanallar,
        fazlar=fazlar,
        kararli_bekleme_s=bekleme,
    )


def _araliklar(zamanlar: list[float], kosul: list[bool], son_t: float) -> list[tuple[float, float]]:
    """Koşulun art arda doğru olduğu örnekleri [başlangıç, bitiş) zaman aralıklarına çevirir."""
    sonuc: list[tuple[float, float]] = []
    bas: float | None = None
    for i, k in enumerate(kosul):
        if k and bas is None:
            bas = zamanlar[i]
        elif not k and bas is not None:
            sonuc.append((bas, zamanlar[i]))
            bas = None
    if bas is not None:
        sonuc.append((bas, son_t))
    return sonuc


def _bosluklu(zamanlar: list[float], degerler: list[float], esik: float) -> tuple[list[float], list[float]]:
    """Veri boşluklarına NaN ekler; çizgi kopma süresini düz bir doğruyla bağlamasın."""
    t_cikti: list[float] = []
    v_cikti: list[float] = []
    for i, (t, v) in enumerate(zip(zamanlar, degerler)):
        if i and t - zamanlar[i - 1] > esik:
            t_cikti.append((t + zamanlar[i - 1]) / 2)
            v_cikti.append(math.nan)
        t_cikti.append(t)
        v_cikti.append(v)
    return t_cikti, v_cikti


def grafik_ciz(yol: Path, ayarlar: Ayarlar, ozet: TestOzeti, ornekler: list[Ornek]) -> None:
    fig = Figure(figsize=(12, 10), dpi=110)
    eksenler = fig.subplots(5, 1, sharex=True, gridspec_kw={"height_ratios": [3, 3, 3, 3, 1.6]})
    fig.subplots_adjust(left=0.08, right=0.98, top=0.93, bottom=0.09, hspace=0.38)
    zamanlar = [o.t_s for o in ornekler]
    son_t = max(ozet.kayit_suresi_s, zamanlar[-1] if zamanlar else 0.0)
    bosluk_esigi = 3.0 / ozet.hz_ayar

    uyari = _araliklar(zamanlar, [o.durum == Durum.UYARI.value for o in ornekler], son_t)
    bosluklar = [(a, b) for a, b in zip(zamanlar, zamanlar[1:]) if b - a > bosluk_esigi]
    mandal = ozet.mandal

    def arka_plan(ax):
        for a, b in uyari:
            ax.axvspan(a, b, color=UYARI_RENGI, alpha=0.35, lw=0)
        if mandal is not None:
            ax.axvspan(mandal.t_s, son_t, color=MANDAL_RENGI.get(mandal.durum, "#ef9a9a"), alpha=0.35, lw=0)
            ax.axvline(mandal.t_s, color="black", ls=":", lw=1.2)
        for a, b in bosluklar:
            ax.axvspan(a, b, facecolor="none", edgecolor=BOSLUK_RENGI, hatch="///", lw=0)

    for ax, ko in zip(eksenler, ozet.kanallar):
        kanal, ka = ko.anahtar, ko.ayar
        degerler = [math.nan if kanal in o.gecersiz else o.degerler[kanal] for o in ornekler]
        arka_plan(ax)
        ax.plot(*_bosluklu(zamanlar, degerler, bosluk_esigi), color="#1565c0", lw=1.0)
        ax.axhline(ka.sinir, color="#c62828", ls="--", lw=1.1)
        if ka.kritik_sinir is not None:
            ax.axhline(ka.kritik_sinir, color=KRITIK_RENGI, ls="-", lw=1.3)
        if ka.alt_sinir is not None:
            ax.axhline(ka.alt_sinir, color=ALT_SINIR_RENGI, ls="--", lw=1.1)
        sonlu = [v for v in degerler if math.isfinite(v)]
        alt, ust = min([0.0, *sonlu]), max([ka.kritik_sinir or ka.sinir, *sonlu])
        ax.set_ylim(alt - 0.04 * (ust - alt), ust + 0.08 * (ust - alt))
        gecersiz_t = [o.t_s for o in ornekler if kanal in o.gecersiz]
        if gecersiz_t:
            ax.plot(gecersiz_t, [0.04] * len(gecersiz_t), "x", color="#c62828", ms=5,
                    transform=ax.get_xaxis_transform(), clip_on=False)
        ax.set_ylabel(ko.birim)
        ax.set_title(f"{ko.ad} — en yüksek {sayi(ko.en_yuksek, ko.basamak)} {ko.birim}, aşım {ko.asim_sayisi}",
                     loc="left", fontsize=10)
        ax.grid(alpha=0.3)

    gaz_ax = eksenler[-1]
    isaretler = kararli_isaretleri(ornekler, ozet.kararli_bekleme_s)
    for a, b in _araliklar(zamanlar, [f is not None for f in isaretler], son_t):
        gaz_ax.axvspan(a, b, color=KARARLI_RENGI, alpha=0.6, lw=0)
    arka_plan(gaz_ax)
    gaz_ax.plot(*_bosluklu(zamanlar, [o.gaz_yuzde for o in ornekler], bosluk_esigi),
                color="#37474f", lw=1.2, drawstyle="steps-post")
    gaz_ax.set_ylim(-8, 112)
    gaz_ax.set_yticks([0, 50, 100])
    gaz_ax.set_ylabel("%")
    gaz_ax.set_title("Gaz komutu (yeşil: kararlı bölge istatistiği alınan örnekler)", loc="left", fontsize=10)
    gaz_ax.grid(alpha=0.3)
    gaz_ax.set_xlabel("zaman (s)")
    gaz_ax.set_xlim(0, son_t)

    baslik = f"Jet motoru testi — senaryo: {ozet.senaryo} — son durum: {ozet.son_durum}"
    if mandal is not None:
        baslik += f" (t = {sayi(mandal.t_s, 2)} s)"
    fig.suptitle(baslik, fontsize=13, weight="bold")

    lejant = [Line2D([], [], color="#1565c0", lw=1.5, label="ölçüm"),
              Line2D([], [], color="#c62828", ls="--", lw=1.2, label="uyarı sınırı")]
    if any(ko.ayar.kritik_sinir is not None for ko in ozet.kanallar):
        lejant.append(Line2D([], [], color=KRITIK_RENGI, lw=1.3, label="kritik sınır"))
    if any(ko.ayar.alt_sinir is not None for ko in ozet.kanallar):
        lejant.append(Line2D([], [], color=ALT_SINIR_RENGI, ls="--", lw=1.2, label="alt sınır"))
    if uyari:
        lejant.append(Patch(color=UYARI_RENGI, alpha=0.5, label="UYARI"))
    if mandal is not None:
        lejant.append(Patch(color=MANDAL_RENGI.get(mandal.durum, "#ef9a9a"), alpha=0.6, label=mandal.durum))
    if bosluklar:
        lejant.append(Patch(facecolor="none", edgecolor=BOSLUK_RENGI, hatch="///", label="veri yok"))
    if any(o.gecersiz for o in ornekler):
        lejant.append(Line2D([], [], marker="x", ls="none", color="#c62828", label="geçersiz değer"))
    fig.legend(handles=lejant, loc="lower center", ncol=len(lejant), frameon=False, fontsize=9)
    fig.savefig(yol)


def _hucre(metin: str) -> str:
    return metin.replace("|", "\\|")


def sinir_metni(ka: KanalAyari) -> str:
    parcalar = []
    if ka.alt_sinir is not None:
        parcalar.append(f"alt {sayi(ka.alt_sinir, 0)}")
    parcalar.append(f"üst {sayi(ka.sinir, 0)} ({sayi(ka.asim_suresi_s, 1)} s)")
    if ka.kritik_sinir is not None:
        parcalar.append(f"kritik {sayi(ka.kritik_sinir, 0)}")
    return " · ".join(parcalar)


def markdown_yaz(yol: Path, ozet: TestOzeti, olaylar: list[OlayKaydi], ayarlar: Ayarlar) -> None:
    m = ozet.mandal
    son_durum = f"**{ozet.son_durum}**" + (f" (t = {sayi(m.t_s, 2)} s) — {m.aciklama}" if m is not None else "")
    hz = (f"{sayi(ozet.hz_olculen, 1)} Hz (ayar: {sayi(ozet.hz_ayar, 0)} Hz, medyan örnek aralığından)"
          if ozet.hz_olculen else "—")
    satirlar = [
        "# Jet Motoru Test Raporu",
        "",
        "| Bilgi | Değer |",
        "|---|---|",
        f"| Test klasörü | `{ozet.klasor.name}` |",
        f"| Başlangıç | {ozet.baslangic} |",
        f"| Senaryo | `{ozet.senaryo}` |",
        f"| Kayıt süresi | {sayi(ozet.kayit_suresi_s, 1)} s |",
        f"| Örnek sayısı | {ozet.ornek_sayisi} (geçersiz değer içeren: {ozet.gecersiz_ornek_sayisi}) |",
        f"| Örnekleme hızı | {hz} |",
        f"| En uzun örnek aralığı | {sayi(ozet.en_uzun_bosluk_s, 2)} s (t = {sayi(ozet.en_uzun_bosluk_t_s, 2)} s) |",
        f"| Son durum | {_hucre(son_durum)} |",
        f"| Bitiş sebebi | {_hucre(ozet.bitis_sebebi)} |",
        "",
        "## Kanal özetleri (tüm test)",
        "",
        "Yalnızca geçerli örnekler kullanılır. Standart sapma örneklem standart sapmasıdır (n − 1). "
        "Aşım sayısı, değerin bir sınırı geçip histerezis payıyla geri dönmesine kadar süren her aşımı bir kez "
        "sayar; aşım süresi bu aşımların toplamıdır.",
        "",
        "| Kanal | Birim | En yüksek | Ortalama | Std. sapma | Sınırlar | Aşım sayısı | Aşım süresi (s) |",
        "|---|---|---:|---:|---:|---|---:|---:|",
    ]
    for k in ozet.kanallar:
        satirlar.append(
            f"| {k.ad} | {k.birim} | {sayi(k.en_yuksek, k.basamak)} | {sayi(k.ortalama, k.basamak)} | "
            f"{sayi(k.std, k.basamak)} | {sinir_metni(k.ayar)} | {k.asim_sayisi} | {sayi(k.asim_suresi_s, 2)} |")

    satirlar += [
        "",
        "## Kararlı çalışma istatistikleri",
        "",
        f"Tüm testin ortalaması rölanti, ivmelenme ve duruşu karıştırır. Bu tablo yalnızca motorun oturduğu "
        f"örnekleri kullanır: gaz komutu rölantide ya da tam gazda en az {sayi(ozet.kararli_bekleme_s, 1)} s sabit "
        f"ve devir, bölümün ilk {sayi(KARARLI_REFERANS_S, 0)} s'lik ortalamasının "
        f"±%{sayi(KARARLI_BANT_ORANI * 100, 0)} "
        f"(en az {sayi(KARARLI_BANT_SIGMA, 0)}σ) bandında. Değerler ortalama ± standart sapmadır.",
        "",
    ]
    if ozet.fazlar:
        baslik = "| Bölge | Süre (s) | " + " | ".join(f"{k.ad} ({k.birim})" for k in ozet.kanallar) + " |"
        satirlar += [baslik, "|---|---:|" + "---:|" * len(ozet.kanallar)]
        for f in ozet.fazlar:
            hucreler = []
            for k in ozet.kanallar:
                ort, std = f.kanallar[k.anahtar]
                hucreler.append(f"{sayi(ort, k.basamak)} ± {sayi(std, k.basamak)}")
            satirlar.append(f"| {f.ad} | {sayi(f.sure_s, 1)} | " + " | ".join(hucreler) + " |")
    else:
        satirlar.append("Bu testte kararlı bölge oluşmadı.")

    satirlar += ["", "## Olaylar", "",
                 "| t (s) | Olay | Kanal | Değer | Durum | Açıklama |",
                 "|---:|---|---|---:|---|---|"]
    for o in olaylar[:EN_FAZLA_OLAY_SATIRI]:
        ka = ayarlar.kanallar.get(o.kanal)
        kanal = ka.ad if ka else ""
        deger = f"{sayi(o.deger, ka.tanim.basamak)} {ka.birim}" if ka and o.deger is not None else ""
        satirlar.append(f"| {sayi(o.t_s, 2)} | {o.olay} | {kanal} | {deger} | {o.durum} | {_hucre(o.aciklama)} |")
    if len(olaylar) > EN_FAZLA_OLAY_SATIRI:
        satirlar.append(f"\nİlk {EN_FAZLA_OLAY_SATIRI} olay gösterildi; tamamı `{OLAY_DOSYASI}` dosyasında.")

    satirlar += ["", "## Grafikler", "",
                 "Kırmızı kesikli çizgi uyarı sınırı, koyu düz çizgi kritik sınır, turuncu kesikli çizgi alt sınırdır. "
                 "Turuncu bant UYARI, kırmızı / mor bant ACIL_DURDURMA / GUVENLI_DURUM, "
                 "taralı alan veri gelmeyen süre, "
                 "kırmızı × geçersiz değerdir. Alttaki panelde gaz komutu ve kararlı bölgeler görünür.",
                 "", f"![Ölçümler]({GRAFIK_DOSYASI})", ""]
    yol.write_text("\n".join(satirlar), encoding="utf-8")


def rapor_uret(klasor: str | Path) -> tuple[Path, TestOzeti]:
    """Test klasöründeki kayıtlardan rapor.md ve grafik.png üretir."""
    klasor = Path(klasor)
    bilgi = _bilgi_oku(klasor)
    ayarlar = ayarlari_yukle(klasor / AYAR_KOPYASI, **bilgi.get("komut_satiri_degisiklikleri", {}))
    ornekler, olaylar = kayitlari_oku(klasor)
    ozet = ozet_hesapla(klasor, ayarlar, bilgi, ornekler, olaylar)
    grafik_ciz(klasor / GRAFIK_DOSYASI, ayarlar, ozet, ornekler)
    markdown_yaz(klasor / RAPOR_DOSYASI, ozet, olaylar, ayarlar)
    return klasor / RAPOR_DOSYASI, ozet


def konsol_ozeti(ozet: TestOzeti) -> str:
    satirlar = ["", f"{'Kanal':<24}{'En yüksek':>12}{'Ortalama':>12}{'Std. sapma':>12}{'Üst sınır':>11}{'Aşım':>6}"]
    for k in ozet.kanallar:
        satirlar.append(f"{k.ad + ' [' + k.birim + ']':<24}{sayi(k.en_yuksek, k.basamak):>12}"
                        f"{sayi(k.ortalama, k.basamak):>12}{sayi(k.std, k.basamak):>12}"
                        f"{sayi(k.ayar.sinir, 0):>11}{k.asim_sayisi:>6}")
    for f in ozet.fazlar:
        parcalar = []
        for k in ozet.kanallar:
            ort, std = f.kanallar[k.anahtar]
            parcalar.append(f"{k.ad} {sayi(ort, k.basamak)} ± {sayi(std, k.basamak)} {k.birim}")
        satirlar.append(f"Kararlı {f.ad.lower()} ({sayi(f.sure_s, 1)} s): " + ", ".join(parcalar))
    satirlar.append("")
    hz = sayi(ozet.hz_olculen, 1) if ozet.hz_olculen else "—"
    satirlar.append(f"Örnek: {ozet.ornek_sayisi} ({hz} Hz), geçersiz değer içeren: {ozet.gecersiz_ornek_sayisi}")
    durum = f"Son durum: {ozet.son_durum}"
    if ozet.mandal is not None:
        durum += f" (t = {sayi(ozet.mandal.t_s, 2)} s, {ozet.mandal.aciklama})"
    satirlar.append(durum)
    return "\n".join(satirlar)
