"""Veri toplama döngüsü.

Sensör simülatöründen gelen paketleri kuyruktan alır, güvenlik izleyiciye verir,
CSV'ye yazar ve canlı grafik tamponunu besler. Mandallı duruma (acil durdurma /
güvenli durum) geçilince simülatöre yakıt kesme komutu gönderir.

Güvenlik kararları bu döngüde verilir, grafik penceresinde değil: pencere donsa ya da
kapatılsa bile izleme ve kayıt aynı hızda sürer.

``TestOturumu`` canlı penceredeki BAŞLAT düğmesine bağlanır: pencere HAZIR durumunda açılır,
kayıt klasörü ve veri toplama ancak BAŞLAT'a basılınca başlar.
"""

from __future__ import annotations

import math
import queue
import threading
import time
import traceback
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from .ayarlar import KANALLAR, Ayarlar
from .izleme import Durum, GuvenlikIzleyici, Olay, OlayTipi, olay_metni
from .kayit import OLAY_DOSYASI, VERI_DOSYASI, OlayKaydedici, VeriKaydedici, kayit_klasoru_olustur
from .simulator import SensorSimulatoru

KUYRUK_BEKLEME_S = 0.02


@dataclass(frozen=True)
class CanliGoruntu:
    """Canlı grafiğin bir karede çizdiği verinin kopyası."""
    t: list[float]
    degerler: dict[str, list[float]]   # geçersiz değerler NaN (grafikte boşluk)
    son: dict[str, float | None]       # son örnek; geçersizse None
    durum: Durum
    asim_sureleri: dict[str, float]
    mandal_sebebi: str
    baglanti_yok: bool
    t_simdi: float
    bitis_sebebi: str | None
    basladi: bool                      # BAŞLAT'a basılmadıysa pencere HAZIR gösterir


class CanliTampon:
    """Veri toplama iş parçacığı ile grafik penceresi arasındaki kilitli halka tampon."""

    def __init__(self, pencere_s: float, ornekleme_hz: float):
        kapasite = int(pencere_s * ornekleme_hz * 1.5) + 10
        self._bosluk_esigi = 3.0 / ornekleme_hz
        self._kilit = threading.Lock()
        self._t: deque[float] = deque(maxlen=kapasite)
        self._v: dict[str, deque[float]] = {k: deque(maxlen=kapasite) for k in KANALLAR}
        self._son: dict[str, float | None] = {k: None for k in KANALLAR}
        self._durum = Durum.NORMAL
        self._asim_sureleri: dict[str, float] = {}
        self._mandal_sebebi = ""
        self._baglanti_yok = False
        self._t_simdi = 0.0
        self._bitis_sebebi: str | None = None
        self._basladi = False

    def basladi_isaretle(self) -> None:
        with self._kilit:
            self._basladi = True

    def ekle(self, t_s: float, degerler: dict[str, float], gecersiz: tuple[str, ...]) -> None:
        with self._kilit:
            if self._t and t_s - self._t[-1] > self._bosluk_esigi:
                # veri boşluğu: araya NaN koy ki çizgi kopma süresini düz bir doğruyla bağlamasın
                self._t.append((t_s + self._t[-1]) / 2)
                for k in KANALLAR:
                    self._v[k].append(math.nan)
            self._t.append(t_s)
            for k in KANALLAR:
                gecerli = k not in gecersiz and degerler.get(k) is not None
                self._v[k].append(degerler[k] if gecerli else math.nan)
                self._son[k] = degerler[k] if gecerli else None

    def durum_yaz(self, izleyici: GuvenlikIzleyici, t_simdi: float) -> None:
        with self._kilit:
            self._durum = izleyici.durum
            self._asim_sureleri = izleyici.asim_sureleri(t_simdi)
            self._mandal_sebebi = izleyici.mandal_sebebi
            self._baglanti_yok = izleyici.baglanti_yok
            self._t_simdi = t_simdi

    def bitir(self, sebep: str) -> None:
        with self._kilit:
            self._bitis_sebebi = sebep

    def goruntu(self) -> CanliGoruntu:
        with self._kilit:
            return CanliGoruntu(
                t=list(self._t),
                degerler={k: list(v) for k, v in self._v.items()},
                son=dict(self._son),
                durum=self._durum,
                asim_sureleri=dict(self._asim_sureleri),
                mandal_sebebi=self._mandal_sebebi,
                baglanti_yok=self._baglanti_yok,
                t_simdi=self._t_simdi,
                bitis_sebebi=self._bitis_sebebi,
                basladi=self._basladi,
            )


class VeriToplayici:
    def __init__(self, ayarlar: Ayarlar, klasor: Path, baslangic: datetime,
                 tampon: CanliTampon | None = None, yazdir: Callable[[str], None] = print):
        self.ayarlar = ayarlar
        self.klasor = klasor
        self.baslangic = baslangic
        self.tampon = tampon
        self.yazdir = yazdir
        self.izleyici = GuvenlikIzleyici(ayarlar)
        self.bitis_sebebi: str | None = None
        self.hata: BaseException | None = None
        self._dur = threading.Event()
        self._elle_durdur = threading.Event()

    def durdur(self) -> None:
        """Testi bitir (pencere kapatıldı vb.). İş parçacığı güvenli."""
        self._dur.set()

    def elle_acil_durdur(self) -> None:
        """Operatörün acil durdurma düğmesi. İş parçacığı güvenli."""
        self._elle_durdur.set()

    def calistir_guvenli(self) -> None:
        """İş parçacığı hedefi: beklenmeyen hatayı yakalayıp saklar."""
        try:
            self.calistir()
        except Exception as exc:  # noqa: BLE001 - ana iş parçacığına raporlanır
            self.hata = exc
            traceback.print_exc()
            if self.tampon is not None:
                self.tampon.bitir(f"hata: {exc}")

    def calistir(self) -> str:
        a = self.ayarlar
        izleyici = self.izleyici
        kuyruk: queue.Queue = queue.Queue()
        t0 = time.perf_counter()
        simulator = SensorSimulatoru(a, kuyruk, t0, self.baslangic)
        sebep = "test süresi doldu"
        yakit_kesildi = False
        if self.tampon is not None:
            self.tampon.basladi_isaretle()

        with VeriKaydedici(self.klasor / VERI_DOSYASI) as veri, \
                OlayKaydedici(self.klasor / OLAY_DOSYASI, self.baslangic) as olay_kaydi:
            def isle(olaylar: list[Olay]) -> None:
                for olay in olaylar:
                    olay_kaydi.yaz(olay)
                    self.yazdir(olay_metni(olay, a))

            isle([Olay(0.0, OlayTipi.TEST_BASLADI, izleyici.durum,
                       aciklama=f"senaryo {a.senaryo.aktif}, {a.test.ornekleme_hz:g} Hz, "
                                f"süre {a.test.sure_s:g} s")])
            simulator.baslat()
            try:
                while True:
                    t = time.perf_counter() - t0
                    if self._dur.is_set():
                        sebep = "kullanıcı durdurdu"
                        break
                    if t >= a.test.sure_s:
                        break
                    if izleyici.mandal_t_s is not None and t - izleyici.mandal_t_s >= a.test.mandal_sonrasi_kayit_s:
                        sebep = f"{izleyici.durum.value} sonrası {a.test.mandal_sonrasi_kayit_s:g} s kayıt tamamlandı"
                        break

                    yeni: list[Olay] = []
                    if self._elle_durdur.is_set() and not izleyici.mandalli:
                        yeni += izleyici.elle_acil_durdur(t)

                    try:
                        paket = kuyruk.get(timeout=KUYRUK_BEKLEME_S)
                    except queue.Empty:
                        paket = None
                    while paket is not None:  # biriken tüm paketleri sırayla işle
                        # Bağlantı denetimi paketin geliş anıyla yapılır; sensörün saatine güvenilmez.
                        sonuc = izleyici.ornek_isle(paket.t_s, paket.degerler, alis_t_s=time.perf_counter() - t0)
                        veri.yaz(paket, sonuc.gecersiz, izleyici.durum)
                        if self.tampon is not None:
                            self.tampon.ekle(paket.t_s, paket.degerler, sonuc.gecersiz)
                        yeni += sonuc.olaylar
                        try:
                            paket = kuyruk.get_nowait()
                        except queue.Empty:
                            paket = None

                    t = time.perf_counter() - t0
                    yeni += izleyici.zaman_asimi_kontrol(t)
                    if izleyici.mandalli and not yakit_kesildi:
                        simulator.yakit_kes()
                        yakit_kesildi = True
                        yeni.append(Olay(t, OlayTipi.YAKIT_KESILDI, izleyici.durum,
                                         aciklama="motora yakıt kesme komutu gönderildi"))
                    isle(yeni)
                    if self.tampon is not None:
                        self.tampon.durum_yaz(izleyici, t)
            except KeyboardInterrupt:
                sebep = "kullanıcı durdurdu (Ctrl+C)"
            finally:
                simulator.durdur()
                isle([Olay(time.perf_counter() - t0, OlayTipi.TEST_BITTI, izleyici.durum, aciklama=sebep)])
                if self.tampon is not None:
                    self.tampon.bitir(sebep)

        self.bitis_sebebi = sebep
        return sebep


def baslik_metni(ayarlar: Ayarlar, klasor: Path) -> str:
    return (f"Jet motoru izleme | senaryo: {ayarlar.senaryo.aktif} | {ayarlar.test.ornekleme_hz:g} Hz | "
            f"süre {ayarlar.test.sure_s:g} s\nKayıt klasörü: {klasor}")


class TestOturumu:
    """Canlı penceredeki BAŞLAT ile başlayan tek bir test.

    Pencere açıldığında hiçbir şey kaydedilmez. ``baslat()`` çağrılınca (BAŞLAT düğmesi / Enter)
    kayıt klasörü açılır ve veri toplama ayrı bir iş parçacığında başlar. Bir program
    çalıştırmasında tek test yapılır; ikinci ``baslat()`` çağrısı yok sayılır.
    """

    __test__ = False  # adı "Test" ile başladığı için pytest bunu test sınıfı sanmasın

    def __init__(self, ayarlar: Ayarlar, ust_klasor: Path, degisiklikler: dict,
                 yazdir: Callable[[str], None] = print):
        self.ayarlar = ayarlar
        self.tampon = CanliTampon(ayarlar.grafik.pencere_s, ayarlar.test.ornekleme_hz)
        self.klasor: Path | None = None
        self.toplayici: VeriToplayici | None = None
        self._ust_klasor = ust_klasor
        self._degisiklikler = degisiklikler
        self._yazdir = yazdir
        self._is: threading.Thread | None = None
        self._kilit = threading.Lock()

    @property
    def basladi(self) -> bool:
        return self.toplayici is not None

    def baslat(self) -> bool:
        """Testi başlatır. Zaten başladıysa hiçbir şey yapmaz ve False döndürür."""
        with self._kilit:
            if self.toplayici is not None:
                return False
            baslangic = datetime.now()
            self.klasor = kayit_klasoru_olustur(self.ayarlar, self._ust_klasor, self._degisiklikler, baslangic)
            self._yazdir(baslik_metni(self.ayarlar, self.klasor))
            self.toplayici = VeriToplayici(self.ayarlar, self.klasor, baslangic, self.tampon, self._yazdir)
            self._is = threading.Thread(target=self.toplayici.calistir_guvenli, name="veri-toplama", daemon=True)
            self._is.start()
            return True

    def elle_acil_durdur(self) -> None:
        if self.toplayici is not None:
            self.toplayici.elle_acil_durdur()

    def durdur(self) -> None:
        if self.toplayici is not None:
            self.toplayici.durdur()

    def bekle(self, zaman_asimi_s: float | None = None) -> None:
        if self._is is not None:
            self._is.join(timeout=zaman_asimi_s)
