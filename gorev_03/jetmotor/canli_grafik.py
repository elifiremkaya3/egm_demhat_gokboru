"""Canlı grafik penceresi (matplotlib).

Pencere HAZIR durumunda açılır; "BAŞLAT" düğmesi veya Enter testi başlatır. Dört kanal 2×2
düzende, son ``pencere_s`` saniyelik kayan pencereyle çizilir. Kırmızı kesikli çizgi uyarı
sınırı, koyu düz çizgi kritik sınır, turuncu kesikli çizgi alt sınırdır. Üstteki bant genel
durumu (HAZIR / NORMAL / UYARI / ACİL DURDURMA / GÜVENLİ DURUM) ve aşımdaki kanalın acil
durdurmaya kalan süresini gösterir. "ACİL DURDUR" düğmesi veya ``a`` tuşu elle acil durdurmadır.

``CanliGrafik`` hem ekrandaki pencereye hem de ekransız bir ``Figure``'a çizebilir;
README'deki ekran görüntüsü aynı sınıfla üretilir.
"""

from __future__ import annotations

import math

from .ayarlar import KANALLAR, Ayarlar
from .bicim import sayi
from .izleme import Durum
from .toplayici import CanliGoruntu, TestOturumu

DURUM_RENGI = {
    Durum.NORMAL: "#2e7d32",
    Durum.UYARI: "#ef6c00",
    Durum.ACIL_DURDURMA: "#c62828",
    Durum.GUVENLI_DURUM: "#6a1b9a",
}
DURUM_ADI = {
    Durum.NORMAL: "NORMAL",
    Durum.UYARI: "UYARI",
    Durum.ACIL_DURDURMA: "ACİL DURDURMA",
    Durum.GUVENLI_DURUM: "GÜVENLİ DURUM",
}
HAZIR_RENGI = "#546e7a"
CIZGI_RENGI = "#1565c0"
SINIR_RENGI = "#c62828"
KRITIK_RENGI = "#4a0000"
ALT_SINIR_RENGI = "#ef6c00"
BASLAT_RENGI, BASLAT_UZERINDE = "#2e7d32", "#43a047"
ACIL_RENGI, ACIL_UZERINDE = "#c62828", "#e53935"
PASIF_RENK = "#b0bec5"


class CanliGrafik:
    def __init__(self, ayarlar: Ayarlar, fig, baslat=None, elle_durdur=None):
        self.ayarlar = ayarlar
        self.fig = fig
        eksenler = fig.subplots(2, 2, sharex=True)
        fig.subplots_adjust(left=0.07, right=0.98, top=0.81, bottom=0.13, hspace=0.35, wspace=0.18)
        self.eksen = {}
        self.cizgi = {}
        for ax, kanal in zip(eksenler.flat, KANALLAR):
            ka = ayarlar.kanallar[kanal]
            (self.cizgi[kanal],) = ax.plot([], [], color=CIZGI_RENGI, lw=1.3)
            ax.axhline(ka.sinir, color=SINIR_RENGI, ls="--", lw=1.1, label=f"uyarı {sayi(ka.sinir, 0)}")
            if ka.kritik_sinir is not None:
                ax.axhline(ka.kritik_sinir, color=KRITIK_RENGI, ls="-", lw=1.4,
                           label=f"kritik {sayi(ka.kritik_sinir, 0)}")
            if ka.alt_sinir is not None:
                ax.axhline(ka.alt_sinir, color=ALT_SINIR_RENGI, ls="--", lw=1.1,
                           label=f"alt {sayi(ka.alt_sinir, 0)}")
            ax.set_ylabel(ka.birim)
            ax.grid(alpha=0.3)
            ax.legend(loc="upper left", fontsize=7, framealpha=0.8, ncol=3)
            self.eksen[kanal] = ax
        for ax in eksenler[1]:
            ax.set_xlabel("zaman (s)")
        self.durum_yazisi = fig.text(0.5, 0.95, "", ha="center", va="center", fontsize=16, weight="bold",
                                     color="white", bbox=dict(boxstyle="round,pad=0.45", fc=DURUM_RENGI[Durum.NORMAL],
                                                              ec="none"))
        self.bilgi_yazisi = fig.text(0.5, 0.905, "", ha="center", va="top", fontsize=10, linespacing=1.4)
        fig.text(0.01, 0.02, "Enter / BAŞLAT: testi başlat    a / ACİL DURDUR: elle acil durdurma    "
                             "q: pencereyi kapat (test durur)", fontsize=8, color="#555555")
        self.baslat_dugmesi = self._dugme((0.685, 0.012, 0.14, 0.055), "BAŞLAT", baslat)
        self.acil_dugmesi = self._dugme((0.84, 0.012, 0.14, 0.055), "ACİL DURDUR", elle_durdur)
        # ilk kare çizilmeden önce de pencere HAZIR görünsün
        self.durum_yazisi.set_text("HAZIR")
        self.durum_yazisi.get_bbox_patch().set_facecolor(HAZIR_RENGI)
        self._dugme_durumu(self.baslat_dugmesi, True, BASLAT_RENGI, BASLAT_UZERINDE, "BAŞLAT")
        self._dugme_durumu(self.acil_dugmesi, False, ACIL_RENGI, ACIL_UZERINDE, "ACİL DURDUR")

    def _dugme(self, yer, etiket, islev):
        from matplotlib.widgets import Button

        dugme = Button(self.fig.add_axes(yer), etiket, color=PASIF_RENK, hovercolor=PASIF_RENK)
        dugme.label.set_color("white")
        dugme.label.set_fontweight("bold")
        if islev is not None:
            dugme.on_clicked(lambda _olay: islev())
        return dugme

    @staticmethod
    def _dugme_durumu(dugme, aktif: bool, renk: str, uzerinde: str, etiket: str) -> None:
        """Etkin düğme renklidir ve tıklanır; pasif düğme gridir ve tıklamayı yok sayar."""
        dugme.set_active(aktif)
        dugme.color = renk if aktif else PASIF_RENK
        dugme.hovercolor = uzerinde if aktif else PASIF_RENK
        dugme.ax.set_facecolor(dugme.color)
        dugme.label.set_text(etiket)

    def guncelle(self, g: CanliGoruntu) -> None:
        a = self.ayarlar
        pencere = a.grafik.pencere_s
        sag = max(g.t_simdi, g.t[-1] if g.t else 0.0, pencere)
        sol = sag - pencere
        for kanal in KANALLAR:
            ka = a.kanallar[kanal]
            ax = self.eksen[kanal]
            self.cizgi[kanal].set_data(g.t, g.degerler[kanal])
            gorunen = [v for t, v in zip(g.t, g.degerler[kanal]) if t >= sol and math.isfinite(v)]
            alt = min([0.0, *gorunen])
            ust = max([ka.kritik_sinir or ka.sinir, *gorunen])
            ax.set_ylim(alt - 0.03 * (ust - alt), ust + 0.12 * (ust - alt))
            son = g.son[kanal]
            if not g.basladi:
                deger = "—"
            elif g.baglanti_yok:
                deger = "veri yok"
            elif son is None:
                deger = "geçersiz değer"
            else:
                deger = f"{sayi(son, ka.tanim.basamak)} {ka.birim}"
            asimda = kanal in g.asim_sureleri
            ax.set_title(f"{ka.ad}: {deger}", loc="left", fontsize=11,
                         color=SINIR_RENGI if asimda else "black", weight="bold" if asimda else "normal")
        self.eksen[KANALLAR[0]].set_xlim(sol, sag)

        if g.basladi:
            baslik = DURUM_ADI[g.durum] + ("  ·  TEST BİTTİ" if g.bitis_sebebi else "")
            renk = DURUM_RENGI[g.durum]
        else:
            baslik, renk = "HAZIR", HAZIR_RENGI
        self.durum_yazisi.set_text(baslik)
        self.durum_yazisi.get_bbox_patch().set_facecolor(renk)
        self.bilgi_yazisi.set_text(self._bilgi_metni(g))

        calisiyor = g.basladi and not g.bitis_sebebi
        self._dugme_durumu(self.baslat_dugmesi, not g.basladi, BASLAT_RENGI, BASLAT_UZERINDE,
                           "BAŞLAT" if not g.basladi else ("ÇALIŞIYOR" if calisiyor else "BİTTİ"))
        self._dugme_durumu(self.acil_dugmesi, calisiyor, ACIL_RENGI, ACIL_UZERINDE, "ACİL DURDUR")

    def _bilgi_metni(self, g: CanliGoruntu) -> str:
        if not g.basladi:
            return (f"Senaryo: {self.ayarlar.senaryo.aktif} · {self.ayarlar.test.ornekleme_hz:g} Hz · "
                    f"{self.ayarlar.test.sure_s:g} s\nBAŞLAT'a (ya da Enter'a) basınca veri toplama ve kayıt başlar.")
        satirlar = []
        if g.mandal_sebebi:
            satirlar.append(f"Sebep: {g.mandal_sebebi} · yakıt kesildi")
        if g.baglanti_yok and g.t:
            satirlar.append(f"Sensör verisi yok: {sayi(g.t_simdi - g.t[-1], 1)} s")
        if g.asim_sureleri and not g.mandal_sebebi:  # mandaldan sonra geri sayımın anlamı kalmaz
            parcalar = []
            for kanal, sure in g.asim_sureleri.items():
                ka = self.ayarlar.kanallar[kanal]
                parcalar.append(f"{ka.ad} {sayi(sure, 1)} / {sayi(ka.asim_suresi_s, 1)} s")
            satirlar.append("Sınır aşımı: " + ", ".join(parcalar))
        if g.bitis_sebebi:
            satirlar.append(f"Test bitti ({g.bitis_sebebi}). Pencere kapanınca rapor üretilir.")
        if not satirlar:
            satirlar.append(f"t = {sayi(g.t_simdi, 1)} s · senaryo: {self.ayarlar.senaryo.aktif}")
        return "\n".join(satirlar[:2])


def canli_izle(ayarlar: Ayarlar, oturum: TestOturumu) -> None:
    """Pencereyi HAZIR durumunda açar; pencere kapanana kadar bekler. Pencere kapanınca test durdurulur."""
    import matplotlib.pyplot as plt
    from matplotlib.animation import FuncAnimation

    fig = plt.figure(figsize=(12, 7.5))
    try:
        fig.canvas.manager.set_window_title("Görev 3 - Jet motoru veri toplama ve güvenlik izleme")
    except AttributeError:
        pass
    grafik = CanliGrafik(ayarlar, fig, baslat=oturum.baslat, elle_durdur=oturum.elle_acil_durdur)

    def tus(olay):
        if olay.key == "enter":
            oturum.baslat()
        elif olay.key == "a":
            oturum.elle_acil_durdur()

    def kare(_):
        g = oturum.tampon.goruntu()
        grafik.guncelle(g)
        if g.bitis_sebebi:
            animasyon.event_source.stop()  # son kare çizildi, işlemciyi boşuna yorma
        return ()

    fig.canvas.mpl_connect("key_press_event", tus)
    fig.canvas.mpl_connect("close_event", lambda _olay: oturum.durdur())
    animasyon = FuncAnimation(fig, kare, interval=ayarlar.grafik.yenileme_ms, cache_frame_data=False)
    plt.show()  # animasyon değişkeni pencere açıkken yaşamalı; yoksa çöp toplayıcı durdurur
