"""Güvenlik izleme durum makinesi.

Durumlar
--------
NORMAL         tüm kanallar sınır içinde
UYARI          en az bir kanal üst ya da alt uyarı sınırının dışında; aşım sürüyor
ACIL_DURDURMA  bir kanal sınır dışında ``asim_suresi_s``'den uzun kaldı, kritik sınırı aştı
               ya da operatör acil durdurmaya bastı                         (mandallı)
GUVENLI_DURUM  sensör bağlantısı koptu, art arda saçma değer geldi ya da sensör dondu
                                                                            (mandallı)

Mandallı durumlardan otomatik çıkış yoktur; gerçek test düzeneklerindeki acil durdurma
gibi, sebep ortadan kalksa bile durum korunur. Her iki mandallı durumda da motora yakıt
kesme komutu gider.

Sınır kontrolünde histerezis vardır: üst aşım ``sinir`` geçilince başlar, değer
``sinir - histerezis`` altına inince biter (alt sınırda tersi). Böylece sınır çevresindeki
gürültü uyarıyı aç-kapa yaptıramaz ve acil durdurma sayacını sıfırlayamaz.

İki saat kullanılır: sınır aşımının süresi sensörün zaman damgasıyla (``t_s``), bağlantı
kopması ise paketin bize ulaştığı anla (``alis_t_s``) ölçülür. Sensörün saatine güvenmeden
"ne zamandır paket gelmiyor" sorusu ancak bu şekilde doğru cevaplanır.

Sınıf saat okumaz; zamanı dışarıdan alır. Bu yüzden birim testlerinde zaman tamamen
denetlenebilir.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import StrEnum

from .ayarlar import Ayarlar, KanalAyari
from .bicim import sayi


class Durum(StrEnum):
    NORMAL = "NORMAL"
    UYARI = "UYARI"
    ACIL_DURDURMA = "ACIL_DURDURMA"
    GUVENLI_DURUM = "GUVENLI_DURUM"


MANDALLI_DURUMLAR = frozenset({Durum.ACIL_DURDURMA, Durum.GUVENLI_DURUM})


class OlayTipi(StrEnum):
    TEST_BASLADI = "TEST_BASLADI"
    SINIR_ASIMI = "SINIR_ASIMI"                  # uyarı (üst ya da alt sınır)
    SINIR_NORMALE_DONDU = "SINIR_NORMALE_DONDU"
    ACIL_DURDURMA = "ACIL_DURDURMA"              # aşım süresi doldu
    KRITIK_SINIR_ASIMI = "KRITIK_SINIR_ASIMI"    # kritik sınır: anında acil durdurma
    ELLE_ACIL_DURDURMA = "ELLE_ACIL_DURDURMA"    # operatör düğmesi
    GECERSIZ_DEGER = "GECERSIZ_DEGER"            # bir kanalda saçma değer dizisi başladı
    SENSOR_ARIZASI = "SENSOR_ARIZASI"            # art arda saçma değer -> güvenli durum
    SENSOR_DONDU = "SENSOR_DONDU"                # değer değişmiyor -> güvenli durum
    BAGLANTI_KOPTU = "BAGLANTI_KOPTU"            # paket gelmiyor -> güvenli durum
    BAGLANTI_GERI_GELDI = "BAGLANTI_GERI_GELDI"
    YAKIT_KESILDI = "YAKIT_KESILDI"
    TEST_BITTI = "TEST_BITTI"


# Mandallı duruma geçiren olaylar (raporda "durma sebebi" olarak aranır).
MANDAL_OLAYLARI = frozenset({OlayTipi.ACIL_DURDURMA, OlayTipi.KRITIK_SINIR_ASIMI, OlayTipi.ELLE_ACIL_DURDURMA,
                             OlayTipi.SENSOR_ARIZASI, OlayTipi.SENSOR_DONDU, OlayTipi.BAGLANTI_KOPTU})

UST, ALT = "üst", "alt"


@dataclass(frozen=True)
class Olay:
    t_s: float
    tip: OlayTipi
    durum: Durum          # olaydan sonraki genel durum
    kanal: str = ""
    deger: float | None = None
    sinir: float | None = None
    aciklama: str = ""


@dataclass(frozen=True)
class IslemSonucu:
    olaylar: list[Olay]
    gecersiz: tuple[str, ...]   # bu örnekte değeri geçersiz (saçma ya da donmuş) olan kanallar


@dataclass
class _KanalIzi:
    asim: str | None = None            # None, UST ya da ALT
    asim_baslangic_s: float = 0.0
    alt_devrede: bool = False          # alt sınır, değer bir kez (alt_sinir + histerezis) üstüne çıkınca izlenir
    ardisik_gecersiz: int = 0
    son_deger: float | None = None
    son_t_s: float = 0.0
    ayni_baslangic_s: float | None = None
    donmus: bool = False


def gecerli_mi(deger: object, ayar: KanalAyari) -> bool:
    """Değer sayı mı, sonlu mu (NaN/sonsuz değil) ve fiziksel olarak mümkün aralıkta mı?"""
    if isinstance(deger, bool) or not isinstance(deger, (int, float)):
        return False
    return math.isfinite(deger) and ayar.gecerli_min <= deger <= ayar.gecerli_max


@dataclass
class GuvenlikIzleyici:
    ayarlar: Ayarlar
    durum: Durum = Durum.NORMAL
    mandal_t_s: float | None = None
    mandal_sebebi: str = ""
    _iz: dict[str, _KanalIzi] = field(init=False)
    _son_alis_t_s: float = field(init=False, default=0.0)
    _baglanti_yok: bool = field(init=False, default=False)

    def __post_init__(self) -> None:
        self._iz = {k: _KanalIzi() for k in self.ayarlar.kanallar}

    # --- durum bilgisi ---------------------------------------------------------------------
    @property
    def mandalli(self) -> bool:
        return self.durum in MANDALLI_DURUMLAR

    @property
    def baglanti_yok(self) -> bool:
        return self._baglanti_yok

    def asim_sureleri(self, t_s: float) -> dict[str, float]:
        """Aşımda olan kanallar ve aşımın kaç saniyedir sürdüğü."""
        return {k: max(0.0, t_s - iz.asim_baslangic_s) for k, iz in self._iz.items() if iz.asim}

    # --- girişler ---------------------------------------------------------------------------
    def ornek_isle(self, t_s: float, degerler: dict[str, float], alis_t_s: float | None = None) -> IslemSonucu:
        """Bir sensör paketini işler; oluşan olayları ve geçersiz kanalları döndürür.

        ``t_s``: paketin sensör zaman damgası. ``alis_t_s``: paketin bize ulaştığı an
        (verilmezse ``t_s`` kullanılır).
        """
        alis = t_s if alis_t_s is None else alis_t_s
        olaylar: list[Olay] = []
        if self._baglanti_yok:
            self._baglanti_yok = False
            olaylar.append(self._olay(t_s, OlayTipi.BAGLANTI_GERI_GELDI,
                                      aciklama=f"{sayi(alis - self._son_alis_t_s, 2)} s paket gelmedi"))
        self._son_alis_t_s = alis

        gecersiz: list[str] = []
        for kanal, ayar in self.ayarlar.kanallar.items():
            if not self._kanal_isle(t_s, kanal, ayar, degerler.get(kanal), olaylar):
                gecersiz.append(kanal)
        self._durumu_tazele()
        return IslemSonucu(olaylar, tuple(gecersiz))

    def zaman_asimi_kontrol(self, alis_simdi_s: float) -> list[Olay]:
        """Bekçi köpeği (watchdog): son paketin gelişinden beri zaman aşımı kadar süre geçtiyse bağlantı koptu."""
        zaman_asimi = self.ayarlar.sensor.baglanti_zaman_asimi_s
        if self._baglanti_yok or alis_simdi_s - self._son_alis_t_s <= zaman_asimi:
            return []
        self._baglanti_yok = True
        return [self._mandalla(alis_simdi_s, Durum.GUVENLI_DURUM, OlayTipi.BAGLANTI_KOPTU,
                               aciklama=f"{sayi(zaman_asimi, 1)} s'dir sensörden paket gelmiyor "
                                        f"(son paket t = {sayi(self._son_alis_t_s, 2)} s)")]

    def elle_acil_durdur(self, t_s: float) -> list[Olay]:
        return [self._mandalla(t_s, Durum.ACIL_DURDURMA, OlayTipi.ELLE_ACIL_DURDURMA,
                               aciklama="operatör acil durdurma düğmesine bastı")]

    # --- kanal denetimi ---------------------------------------------------------------------
    def _kanal_isle(self, t_s: float, kanal: str, ayar: KanalAyari, deger: object, olaylar: list[Olay]) -> bool:
        """Bir kanalın bir örneğini denetler. Değer kullanılabilirse True döndürür."""
        iz = self._iz[kanal]
        if not gecerli_mi(deger, ayar):
            self._gecersiz_deger(t_s, kanal, ayar, deger, olaylar)
            return False
        iz.ardisik_gecersiz = 0
        if self._donma_denetle(t_s, kanal, ayar, deger, olaylar):
            return False  # donmuş sensörün değeri ölçüm sayılmaz
        self._sinir_denetle(t_s, kanal, ayar, deger, olaylar)
        return True

    def _gecersiz_deger(self, t_s: float, kanal: str, ayar: KanalAyari, deger: object, olaylar: list[Olay]) -> None:
        iz = self._iz[kanal]
        iz.ardisik_gecersiz += 1
        iz.son_deger, iz.ayni_baslangic_s = None, None  # bozuk paket donma sayacını da bozar
        d = deger if isinstance(deger, (int, float)) and not isinstance(deger, bool) else None
        esik = self.ayarlar.sensor.ardisik_gecersiz_esigi
        if iz.ardisik_gecersiz == 1:
            olaylar.append(self._olay(
                t_s, OlayTipi.GECERSIZ_DEGER, kanal=kanal, deger=d,
                aciklama=f"geçerli aralık [{sayi(ayar.gecerli_min, 0)}; {sayi(ayar.gecerli_max, 0)}]"))
        if iz.ardisik_gecersiz == esik:
            olaylar.append(self._mandalla(t_s, Durum.GUVENLI_DURUM, OlayTipi.SENSOR_ARIZASI, kanal=kanal, deger=d,
                                          aciklama=f"{ayar.ad}: art arda {esik} geçersiz örnek"))

    def _donma_denetle(self, t_s: float, kanal: str, ayar: KanalAyari, deger: float, olaylar: list[Olay]) -> bool:
        """Gürültülü bir ölçüm birebir aynı değeri tekrar etmez. ``donma_suresi_s`` boyunca aynı değer
        geliyorsa sensör donmuştur. Geçerli aralığın alt ucu muaftır (duran motor gerçekten 0 rpm okur).
        Kanal donmuşsa True döndürür."""
        iz = self._iz[kanal]
        # Arada veri boşluğu varsa (bağlantı kopup geri geldiyse) iki aynı değer donma kanıtı değildir.
        kesintisiz = t_s - iz.son_t_s <= self.ayarlar.sensor.baglanti_zaman_asimi_s
        if deger == iz.son_deger and deger > ayar.gecerli_min and kesintisiz:
            if iz.ayni_baslangic_s is None:
                iz.ayni_baslangic_s = iz.son_t_s
            sure = t_s - iz.ayni_baslangic_s
            if not iz.donmus and sure >= self.ayarlar.sensor.donma_suresi_s:
                iz.donmus = True
                iz.asim = None  # donmuş değerle sürdürülen aşım geçersizdir
                olaylar.append(self._mandalla(
                    t_s, Durum.GUVENLI_DURUM, OlayTipi.SENSOR_DONDU, kanal=kanal, deger=deger,
                    aciklama=f"{ayar.ad} {sayi(sure, 1)} s boyunca birebir aynı değeri veriyor"))
        else:
            iz.ayni_baslangic_s = None
            iz.donmus = False
        iz.son_deger, iz.son_t_s = deger, t_s
        return iz.donmus

    def _sinir_denetle(self, t_s: float, kanal: str, ayar: KanalAyari, deger: float, olaylar: list[Olay]) -> None:
        iz = self._iz[kanal]
        if ayar.alt_sinir is not None and not iz.alt_devrede and deger >= ayar.alt_sinir + ayar.histerezis:
            iz.alt_devrede = True
        ust_disinda = deger > ayar.sinir
        # Mandaldan sonra yakıt kesildiği için devirin düşmesi beklenir; alt sınır o zaman izlenmez.
        alt_disinda = (ayar.alt_sinir is not None and iz.alt_devrede and not self.mandalli
                       and deger < ayar.alt_sinir)

        if iz.asim is None and (ust_disinda or alt_disinda):
            iz.asim, iz.asim_baslangic_s = (UST if ust_disinda else ALT), t_s
            olaylar.append(self._olay(t_s, OlayTipi.SINIR_ASIMI, kanal=kanal, deger=deger,
                                      sinir=ayar.sinir if ust_disinda else ayar.alt_sinir,
                                      aciklama=f"{iz.asim} sınır"))
        elif (iz.asim == UST and deger < ayar.sinir - ayar.histerezis) or \
                (iz.asim == ALT and deger > ayar.alt_sinir + ayar.histerezis):
            sinir = ayar.sinir if iz.asim == UST else ayar.alt_sinir
            iz.asim = None
            olaylar.append(self._olay(t_s, OlayTipi.SINIR_NORMALE_DONDU, kanal=kanal, deger=deger, sinir=sinir,
                                      aciklama=f"aşım {sayi(t_s - iz.asim_baslangic_s, 2)} s sürdü"))

        if ayar.kritik_sinir is not None and deger > ayar.kritik_sinir and not self.mandalli:
            olaylar.append(self._mandalla(
                t_s, Durum.ACIL_DURDURMA, OlayTipi.KRITIK_SINIR_ASIMI, kanal=kanal, deger=deger,
                sinir=ayar.kritik_sinir, aciklama=f"{ayar.ad} kritik sınırı aştı; süre beklenmeden durduruldu"))
        elif iz.asim and not self.mandalli and t_s - iz.asim_baslangic_s >= ayar.asim_suresi_s:
            yon = "sınır üstünde" if iz.asim == UST else "alt sınırın altında"
            olaylar.append(self._mandalla(
                t_s, Durum.ACIL_DURDURMA, OlayTipi.ACIL_DURDURMA, kanal=kanal, deger=deger,
                sinir=ayar.sinir if iz.asim == UST else ayar.alt_sinir,
                aciklama=f"{ayar.ad} {sayi(ayar.asim_suresi_s, 1)} s boyunca {yon} kaldı"))

    # --- iç işler ---------------------------------------------------------------------------
    def _durumu_tazele(self) -> None:
        if not self.mandalli:
            self.durum = Durum.UYARI if any(iz.asim for iz in self._iz.values()) else Durum.NORMAL

    def _olay(self, t_s: float, tip: OlayTipi, **alanlar) -> Olay:
        self._durumu_tazele()
        return Olay(t_s, tip, self.durum, **alanlar)

    def _mandalla(self, t_s: float, yeni_durum: Durum, tip: OlayTipi, **alanlar) -> Olay:
        """İlk mandal durumu belirler; sonraki arızalar yalnızca kayda geçer, durumu değiştirmez."""
        if not self.mandalli:
            self.durum = yeni_durum
            self.mandal_t_s = t_s
            self.mandal_sebebi = alanlar.get("aciklama", tip.value)
        return Olay(t_s, tip, self.durum, **alanlar)


def olay_metni(olay: Olay, ayarlar: Ayarlar) -> str:
    """Konsol için tek satırlık olay açıklaması."""
    parcalar = [f"[{sayi(olay.t_s, 2):>7} s]", f"{olay.tip.value:<20}"]
    if olay.kanal:
        ka = ayarlar.kanallar[olay.kanal]
        parcalar.append(ka.ad)
        if olay.deger is not None:
            parcalar.append(f"= {sayi(olay.deger, ka.tanim.basamak)} {ka.birim}")
        if olay.sinir is not None:
            parcalar.append(f"(sınır {sayi(olay.sinir, 0)})")
    if olay.aciklama:
        parcalar.append(f"- {olay.aciklama}")
    return " ".join(parcalar)
