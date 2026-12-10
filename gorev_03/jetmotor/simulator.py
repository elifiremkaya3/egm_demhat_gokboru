"""Jet motoru test düzeneği simülatörü.

``MotorModeli`` küçük bir turbojetin devir, egzoz sıcaklığı (EGT), itki ve yakıt
akışını birinci derece gecikmelerle hesaplar; ``olc()`` bu değerlere sensör
gürültüsü ve seçilen arıza senaryosunu ekler.

``SensorSimulatoru`` modeli ayrı bir iş parçacığında sabit hızda örnekler ve
paketleri bir kuyruğa koyar. Bu, seri porttan veri gönderen gerçek bir veri
toplama kartını taklit eder: izleme tarafı veriyi yalnızca kuyruktan görür,
bağlantı koptuğunda kuyruğa paket gelmez.
"""

from __future__ import annotations

import math
import queue
import random
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

from .ayarlar import KANALLAR, Ayarlar, SenaryoAyari, SimulatorAyari

# 16 bitlik işaretli tamsayının en küçük değeri: bozuk ADC / haberleşme paketinin tipik izi.
SACMA_DEVIR_DEGERI = -32768.0
YAKIT_VANASI_ZAMAN_SABITI_S = 0.3   # yakıt akışının gaz değişimini izleme hızı
YAKIT_KESME_ZAMAN_SABITI_S = 0.15   # kesme vanası kapanınca akışın sönme hızı
KISA_ASIM_RAMPA_S = 0.2
KRITIK_SICRAMA_SURESI_S = 0.3       # kritik_sicaklik senaryosunda sıçramanın tepeye çıkma süresi


@dataclass(frozen=True, slots=True)
class SensorPaketi:
    t_s: float                  # test başlangıcından beri geçen süre (sensör zaman damgası)
    zaman: datetime             # duvar saati zaman damgası
    degerler: dict[str, float]  # kanal anahtarı -> ölçülen değer
    gaz_komutu_yuzde: float = 0.0  # düzenek kontrolcüsünün o anki gaz komutu (0 = rölanti)
    yakit_kesik: bool = False      # yakıt kesme vanası kapalı mı


def _yaklas(simdiki: float, hedef: float, dt: float, tau: float) -> float:
    """Birinci derece gecikme: değeri tau zaman sabitiyle hedefe yaklaştırır (dt'den bağımsız tam çözüm)."""
    return hedef + (simdiki - hedef) * math.exp(-dt / tau)


class MotorModeli:
    """Tek makaralı küçük turbojetin basit dinamik modeli + sensör gürültüsü + arıza senaryoları."""

    def __init__(self, sim: SimulatorAyari, senaryo: SenaryoAyari, rng: random.Random | None = None):
        self.sim = sim
        self.senaryo = senaryo
        self.rng = rng if rng is not None else random.Random(sim.tohum)
        self.devir = 0.0
        self.yakit = 0.0
        self.egt = sim.egt_ortam_c
        self.egt_ek = 0.0          # asiri_sicaklik senaryosunda yanmadan gelen fazla ısı
        self.egt_sicrama = 0.0     # kritik_sicaklik senaryosunda ani sıcak nokta
        self.yakit_kesik = False
        self.alev_sondu = False    # alev_sonmesi senaryosu: yanma durdu, yakıt akmaya devam ediyor
        self._son_t: float | None = None
        self._donmus_egt: float | None = None

    def gaz(self, t: float) -> float:
        """Gaz profilinden t anındaki gaz oranı (0 = rölanti, 1 = tam gaz)."""
        profil = self.sim.gaz_profili
        if t <= profil[0][0]:
            return profil[0][1] / 100.0
        for (t1, g1), (t2, g2) in zip(profil, profil[1:]):
            if t <= t2:
                return (g1 + (g2 - g1) * (t - t1) / (t2 - t1)) / 100.0
        return profil[-1][1] / 100.0

    def yakit_kes(self) -> None:
        """Acil durdurma / güvenli durum komutu: yakıt kesilir, motor durur."""
        self.yakit_kesik = True

    def gaz_komutu(self, t: float) -> float:
        """Kontrolcünün gaz komutu, yüzde. Yakıt kesilince komut sıfırlanır."""
        return 0.0 if self.yakit_kesik else 100.0 * self.gaz(t)

    def adim(self, t: float) -> dict[str, float]:
        """Modeli t anına ilerletir; gürültüsüz gerçek değerleri döndürür."""
        dt = 0.0 if self._son_t is None else max(0.0, t - self._son_t)
        self._son_t = t
        s, sn = self.sim, self.senaryo

        if sn.aktif == "alev_sonmesi" and t >= sn.ariza_baslangic_s:
            self.alev_sondu = True
        yanma_yok = self.yakit_kesik or self.alev_sondu
        hedef_devir = 0.0 if yanma_yok else s.devir_rolanti + self.gaz(t) * (s.devir_maks - s.devir_rolanti)
        self.devir = _yaklas(self.devir, hedef_devir, dt, s.devir_zaman_sabiti_s)
        oran = min(max((self.devir - s.devir_rolanti) / (s.devir_maks - s.devir_rolanti), 0.0), 1.0)

        if self.yakit_kesik:
            self.yakit = _yaklas(self.yakit, 0.0, dt, YAKIT_KESME_ZAMAN_SABITI_S)
            self.egt = _yaklas(self.egt, s.egt_ortam_c, dt, s.egt_soguma_zaman_sabiti_s)
        elif self.alev_sondu:
            # Yanma yok ama pompa yakıt basmaya devam ediyor: yanmamış yakıt birikir (tehlikeli durum).
            yakit_hedef = s.yakit_rolanti_ml_dk + (s.yakit_maks_ml_dk - s.yakit_rolanti_ml_dk) * oran ** 1.5
            self.yakit = _yaklas(self.yakit, yakit_hedef, dt, YAKIT_VANASI_ZAMAN_SABITI_S)
            self.egt = _yaklas(self.egt, s.egt_ortam_c, dt, s.egt_soguma_zaman_sabiti_s)
        else:
            yakit_hedef = s.yakit_rolanti_ml_dk + (s.yakit_maks_ml_dk - s.yakit_rolanti_ml_dk) * oran ** 1.5
            self.yakit = _yaklas(self.yakit, yakit_hedef, dt, YAKIT_VANASI_ZAMAN_SABITI_S)
            if sn.aktif == "asiri_sicaklik" and t >= sn.ariza_baslangic_s:
                self.egt_ek += sn.asiri_sicaklik_artis_c_s * dt
            egt_hedef = s.egt_rolanti_c + (s.egt_maks_c - s.egt_rolanti_c) * oran + self.egt_ek
            self.egt = _yaklas(self.egt, egt_hedef, dt, s.egt_zaman_sabiti_s)

        if sn.aktif == "kritik_sicaklik" and t >= sn.ariza_baslangic_s and not yanma_yok:
            artis = sn.kritik_sicaklik_genlik_c * dt / KRITIK_SICRAMA_SURESI_S
            self.egt_sicrama = min(sn.kritik_sicaklik_genlik_c, self.egt_sicrama + artis)
        else:
            self.egt_sicrama = _yaklas(self.egt_sicrama, 0.0, dt, s.egt_soguma_zaman_sabiti_s)

        return {
            "devir": self.devir,
            "egzoz_sicakligi": self.egt + self._kisa_asim(t) + self.egt_sicrama,
            "itki": s.itki_maks_n * (self.devir / s.devir_maks) ** 2,
            "yakit_akisi": self.yakit,
        }

    def _kisa_asim(self, t: float) -> float:
        """kisa_asim senaryosu: EGT'ye eklenen yamuk biçimli geçici sıçrama."""
        sn = self.senaryo
        if sn.aktif != "kisa_asim" or self.yakit_kesik or self.alev_sondu:
            return 0.0
        x = t - sn.ariza_baslangic_s
        toplam = sn.kisa_asim_sure_s + 2 * KISA_ASIM_RAMPA_S
        if x < 0 or x > toplam:
            return 0.0
        if x < KISA_ASIM_RAMPA_S:
            return sn.kisa_asim_genlik_c * x / KISA_ASIM_RAMPA_S
        if x > toplam - KISA_ASIM_RAMPA_S:
            return sn.kisa_asim_genlik_c * (toplam - x) / KISA_ASIM_RAMPA_S
        return sn.kisa_asim_genlik_c

    def olc(self, t: float) -> dict[str, float] | None:
        """Sensör okuması: gerçek değer + gürültü + senaryo arızası. None = bağlantı yok, paket gelmedi."""
        gercek = self.adim(t)
        sn = self.senaryo
        if sn.aktif == "baglanti_kopmasi" and sn.ariza_baslangic_s <= t < sn.ariza_baslangic_s + sn.kopma_suresi_s:
            return None
        olcum = {k: gercek[k] + self.rng.gauss(0.0, self.sim.gurultu[k]) for k in KANALLAR}
        # Takometre (frekans ölçer) ve türbin tipi debimetre yapıları gereği eksi değer üretemez.
        olcum["devir"] = max(0.0, olcum["devir"])
        olcum["yakit_akisi"] = max(0.0, olcum["yakit_akisi"])
        if sn.aktif == "sacma_deger" and sn.ariza_baslangic_s <= t < sn.ariza_baslangic_s + sn.sacma_deger_suresi_s:
            olcum["devir"] = SACMA_DEVIR_DEGERI
        if sn.aktif == "donmus_sensor" and t >= sn.ariza_baslangic_s:
            # EGT sensörü (ör. takılan ADC) son okuduğu değeri göndermeye devam eder.
            if self._donmus_egt is None:
                self._donmus_egt = olcum["egzoz_sicakligi"]
            olcum["egzoz_sicakligi"] = self._donmus_egt
        return olcum


class SensorSimulatoru:
    """Motor modelini sabit hızda örnekleyip paketleri kuyruğa koyan arka plan iş parçacığı."""

    def __init__(self, ayarlar: Ayarlar, kuyruk: queue.Queue, t0: float, baslangic_zamani: datetime,
                 model: MotorModeli | None = None):
        self.model = model if model is not None else MotorModeli(ayarlar.simulator, ayarlar.senaryo)
        self._periyot = 1.0 / ayarlar.test.ornekleme_hz
        self._kuyruk = kuyruk
        self._t0 = t0
        self._baslangic_zamani = baslangic_zamani
        self._dur = threading.Event()
        self._yakit_kes = threading.Event()
        self._is = threading.Thread(target=self._calis, name="sensor-simulatoru", daemon=True)

    def baslat(self) -> None:
        self._is.start()

    def durdur(self) -> None:
        self._dur.set()
        if self._is.is_alive():
            self._is.join(timeout=2.0)

    def yakit_kes(self) -> None:
        """İzleme tarafından gelen yakıt kesme komutu (iş parçacığı güvenli)."""
        self._yakit_kes.set()

    def _calis(self) -> None:
        sonraki = time.perf_counter()
        while not self._dur.is_set():
            t = time.perf_counter() - self._t0
            if self._yakit_kes.is_set():
                self.model.yakit_kes()
            olcum = self.model.olc(t)
            if olcum is not None:
                self._kuyruk.put(SensorPaketi(t, self._baslangic_zamani + timedelta(seconds=t), olcum,
                                              self.model.gaz_komutu(t), self.model.yakit_kesik))
            # Mutlak zaman çizelgesi: uyku süresindeki küçük sapmalar birikmez, ortalama hız sabit kalır.
            sonraki += self._periyot
            bekle = sonraki - time.perf_counter()
            if bekle > 0:
                time.sleep(bekle)
            elif bekle < -self._periyot:
                sonraki = time.perf_counter()  # çok geride kalındıysa kaçırılan örnekleri toplu üretme
