# Görev 3 — Jet Motoru Veri Toplama ve Güvenlik İzleme

[![Görev 3 testleri](https://github.com/elifiremkaya3/egm_demhat_gokboru/actions/workflows/gorev_03_testler.yml/badge.svg)](https://github.com/elifiremkaya3/egm_demhat_gokboru/actions/workflows/gorev_03_testler.yml)

Motor test düzeneğinden gelen devir, egzoz sıcaklığı (EGT), itki ve yakıt akışı verisini
kaydeden, canlı gösteren ve güvenlik sınırları aşılınca uyarı veren yazılım. Gerçek düzenek
yerine, veriyi ayrı bir iş parçacığından seri port gibi gönderen bir sensör simülatörü kullanılır.

| Madde | İçerik | Dosya |
| --- | --- | --- |
| 01 | Devir (rpm), EGT (°C), itki (N), yakıt akışı (ml/dk); saniyede 20 örnek (en az 10), Gauss gürültüsü, sekiz arıza senaryosu | `jetmotor/simulator.py` |
| 02 | Zaman damgalı CSV kaydı (gaz komutuyla birlikte) + canlı grafik | `jetmotor/kayit.py`, `jetmotor/canli_grafik.py` |
| 03 | Sınırlar koddan bağımsız `ayarlar.toml`'da; aşımda UYARI, aşım sürerse ya da kritik sınır geçilirse ACİL DURDURMA, olay kaydı | `ayarlar.toml`, `jetmotor/ayarlar.py`, `jetmotor/izleme.py` |
| 04 | Bağlantı kopması, saçma değer (ör. eksi devir) ve donmuş sensör algılanır → GÜVENLİ DURUM | `jetmotor/izleme.py`, `jetmotor/toplayici.py` |
| 05 | Kayıttan özet rapor: en yüksek, ortalama, standart sapma, sınır aşım sayısı, kararlı bölge istatistikleri, grafikler | `jetmotor/rapor.py` |

Windows'ta üretilmiş örnek bir kayıt (veri, olaylar, rapor, grafik): [`ornek_kayit/`](ornek_kayit/)

## Kurulum ve çalıştırma

Python 3.11 veya üstü gerekir (ayar dosyası standart kütüphanedeki `tomllib` ile okunur).
Python 3.11 ve 3.14 ile, Windows ve Linux'ta test edilir. Komutlar deponun kök dizininden
çalıştırılır (Windows'ta `python` yerine `py -3.14` de yazılabilir):

```bash
pip install -r gorev_03/requirements.txt
python gorev_03/main.py                              # canlı pencere HAZIR açılır, BAŞLAT ile test başlar
python gorev_03/main.py --senaryo kritik_sicaklik    # EGT kritik sınırı geçer: beklemeden acil durdurma
python gorev_03/main.py --grafiksiz --sure 30        # pencere açmadan çalıştır
python gorev_03/main.py --rapor gorev_03/kayitlar/<test_klasoru>   # raporu kayıttan yeniden üret
python -m pytest gorev_03/tests -q                   # 92 birim testi
```

Canlı pencere HAZIR durumunda açılır; test **BAŞLAT** düğmesine (ya da Enter'a) basınca başlar ve
kayıt klasörü o anda oluşturulur. `--grafiksiz` modda test hemen başlar. Test, süre dolunca (60 s) ya
da acil durdurma / güvenli durumdan 8 s sonra kendiliğinden biter. Canlı pencere açık kalır; pencere
kapanınca rapor üretilir ve özet terminale yazılır. Pencere test bitmeden kapatılırsa test durur, o
ana kadarki kayıt raporlanır; hiç başlatılmadan kapatılırsa kayıt oluşturulmaz. Her olay terminale de
yazılır:

```
[  30,75 s] SINIR_ASIMI          Egzoz sıcaklığı = 756,2 °C (sınır 750) - üst sınır
[  32,75 s] ACIL_DURDURMA        Egzoz sıcaklığı = 774,0 °C (sınır 750) - Egzoz sıcaklığı 2,0 s boyunca sınır üstünde kaldı
[  32,75 s] YAKIT_KESILDI        - motora yakıt kesme komutu gönderildi
```

| Parametre | Açıklama |
| --- | --- |
| `--senaryo` | Aşağıdaki sekiz senaryodan biri |
| `--sure` | Test süresi, s |
| `--hz` | Örnekleme hızı, Hz (10'dan azı reddedilir) |
| `--grafiksiz` | Canlı pencere açmaz |
| `--ayar` | Başka bir ayar dosyası |
| `--cikti` | Kayıt klasörlerinin yeri (varsayılan `gorev_03/kayitlar/`) |
| `--rapor KLASOR` | Test yapmadan, kayıtlı bir testin raporunu yeniden üretir |

Çıkış kodu: `0` test normal bitti ya da hiç başlatılmadı, `1` acil durdurma veya güvenli duruma
geçildi, `2` ayar / girdi hatası, `3` beklenmeyen hata.

### Senaryolar

Motor profili: 0–8 s rölanti, 8–18 s tam gaza çıkış, 18–40 s tam gaz, 40–50 s rölantiye iniş.
Arıza t = 25 s'de, motor tam gazdayken başlar.

| Senaryo | Ne olur | Sonuç |
| --- | --- | --- |
| `normal` | — | NORMAL, aşım yok |
| `kisa_asim` | EGT 1,2 s boyunca 100 °C sıçrar | UYARI; aşım 2 s dolmadan bittiği için NORMAL'e döner |
| `asiri_sicaklik` | EGT saniyede 15 °C artar | t ≈ 30,8 s UYARI, 2 s sonra ACİL DURDURMA (süreli kural) |
| `kritik_sicaklik` | EGT 0,3 s içinde 220 °C sıçrar | t ≈ 25,2 s kritik sınır (850 °C) aşılır, beklemeden ACİL DURDURMA |
| `alev_sonmesi` | Yanma durur; pompa yakıt basmaya devam eder | Devir t ≈ 26,9 s alt sınırın (30 000 rpm) altına iner, 0,5 s sonra ACİL DURDURMA, yakıt kesilir |
| `baglanti_kopmasi` | 3 s hiç paket gelmez | t ≈ 25,5 s GÜVENLİ DURUM; veri geri gelince de durum korunur |
| `sacma_deger` | Devir −32768 okur (bozuk 16 bitlik paketin tipik izi) | 3 ardışık geçersiz örnekte (t ≈ 25,1 s) GÜVENLİ DURUM |
| `donmus_sensor` | EGT sensörü son değerinde takılı kalır | 1 s sonra (t ≈ 26,0 s) GÜVENLİ DURUM |

### Canlı pencere

![Canlı pencere: uyarı](docs/canli_uyari.png)

* Üstteki bant genel durumdur: HAZIR (gri, test başlamadı), NORMAL (yeşil), UYARI (turuncu),
  ACİL DURDURMA (kırmızı), GÜVENLİ DURUM (mor). Altında aşımdaki kanal ve acil durdurmaya kalan süre
  görünür (yukarıda: EGT 1,1 / 2,0 s).
* Kırmızı kesikli çizgi uyarı sınırı, koyu düz çizgi kritik sınır, turuncu kesikli çizgi alt
  sınırdır; aşımdaki kanalın başlığı kırmızıya döner.
* **BAŞLAT** düğmesi veya Enter testi başlatır; test başlayınca düğme "ÇALIŞIYOR" olur ve pasifleşir.
* **ACİL DURDUR** düğmesi veya `a` tuşu elle acil durdurmadır; yalnızca test çalışırken etkindir.
  `q` pencereyi kapatır.
* Veri kesilince başlıklarda "veri yok" yazar, çizgi boşlukla kesilir:

![Canlı pencere: güvenli durum](docs/canli_guvenli_durum.png)

## Güvenlik mantığı

| Durum | Ne zaman | Çıkış |
| --- | --- | --- |
| NORMAL | Tüm kanallar sınırlar içinde | — |
| UYARI | Bir kanal uyarı sınırını (`sinir`) geçti ya da alt sınırın (`alt_sinir`) altına indi | Değer histerezis payıyla geri dönünce NORMAL |
| ACIL_DURDURMA | Aşım `asim_suresi_s` boyunca kesintisiz sürdü, `kritik_sinir` aşıldı ya da operatör düğmeye bastı | Yok (mandallı) |
| GUVENLI_DURUM | `baglanti_zaman_asimi_s` (0,5 s) boyunca paket gelmedi, bir kanalda art arda `ardisik_gecersiz_esigi` (3) geçersiz değer geldi ya da bir kanal `donma_suresi_s` (1 s) boyunca birebir aynı değeri verdi | Yok (mandallı) |

* Mandallı duruma geçilince simülatöre yakıt kesme komutu gider ve motorun duruşu 8 s daha
  kaydedilir. Durum kendiliğinden kalkmaz.
* Geçersiz değer: sayı olmayan, NaN / sonsuz ya da `gecerli_min`–`gecerli_max` dışındaki değer.
  CSV'ye ham hâliyle yazılır ama sınır kontrolüne ve istatistiğe girmez. Bozuk bir kanal diğer
  kanalların sınır kontrolünü engellemez. Donduğu anlaşılan kanalın değerleri de geçersiz sayılır.
* Takometre ve debimetre yapıları gereği eksi değer üretemez; simülatör bu iki kanalı sıfırda
  keser. Bu yüzden eksi devir yalnızca arıza demektir.

```
SensorSimulatoru (iş parçacığı, 20 Hz) ──kuyruk──▶ VeriToplayici (iş parçacığı)
        ▲                                             ├─ GuvenlikIzleyici (durum makinesi)
        └────────── yakıt kesme komutu ───────────────┤─ veri.csv, olaylar.csv
                                                      └─ CanliTampon ──▶ canlı grafik (ana iş parçacığı)
```

### Tasarım kararları

| Karar | Neden |
| --- | --- |
| Güvenlik kararları veri toplama iş parçacığında | Grafik penceresi donsa ya da kapansa da izleme ve kayıt aynı hızda sürer. |
| İki kademeli üst sınır: süreli uyarı + anında kritik | Küçük bir aşım geçici olabilir, süre tanınır. Büyük bir aşım beklemeye değmez: 1000 °C'de 2 s beklemek motora zarar verir. |
| Histerezis | Sınır çevresinde dolaşan gürültü uyarıyı aç-kapa yaptıramaz ve acil durdurma sayacını sıfırlayamaz. |
| Alt sınır motor oturunca devreye girer | Çalıştırmada devir zaten sıfırdan başlar. Rölantiye ulaştıktan sonraki düşüş alev sönmesidir. Mandaldan sonra izlenmez; yakıt kesildiği için düşüş beklenir. |
| Mandal kendiliğinden kalkmaz | Sebep anlaşılmadan motor yeniden çalıştırılmamalı; operatör inceleyip testi yeniden başlatır. |
| Güvenli durumda da yakıt kesilir | Ölçülemeyen motor çalıştırılmaz (fail-safe). |
| Tek bozuk paket durdurmaz, 3 ardışık paket durdurur | Haberleşmede tek paket bozulabilir; 3 paket 0,15 s içinde karar verir. |
| Donmuş sensör tespiti | Veri gelmeye devam ettiği için bağlantı kontrolü bunu yakalayamaz. Gürültülü bir ölçüm birebir tekrar etmez. Geçerli aralığın alt ucu muaftır (duran motor gerçekten 0 rpm okur); veri boşluğundan sonraki tekrar donma sayılmaz. |
| Bağlantı kontrolü paketin geliş zamanıyla | Sensörün saati kayabilir; "ne zamandır paket gelmiyor" sorusunu yazılımın kendi saati cevaplar. Aşım süresi ise sensörün zaman damgasıyla ölçülür. |
| Kayıt satır satır, rapor yalnızca kayıttan | Program çökse de veri kalır. Rapor test sonrası bağımsız olarak yeniden üretilebilir; kullanılan ayarların kopyası saklanır. |
| Kararlı bölge istatistiği | Tüm testin ortalaması rölantiyi, ivmelenmeyi ve duruşu karıştırır; anlamlı karşılaştırma motor oturmuşken yapılır. |
| Simülatör ayrı iş parçacığında, kuyrukla | Gerçek bir veri toplama kartı gibi davranır; izleme tarafı veriyi yalnızca kuyruktan görür, simülatörün içine erişmez. |

## Ayar dosyası

Sınırlar kodda değil `ayarlar.toml`'dadır. Dosya her çalıştırmada doğrulanır; eksik veya yazım
hatalı anahtar, sayı yerine metin, 10 Hz'ten düşük örnekleme, uyarı sınırının altında kalan kritik
sınır gibi hatalarda program başlamadan anlaşılır bir mesaj verir:

```
Ayar hatası: ayarlar.toml: [kanallar.egzoz_sicakligi] 'histerezis' eksik ('histerisis' yazım hatası olabilir)
```

| Kanal | Uyarı (`sinir`) | `asim_suresi_s` | Kritik | Alt | Histerezis | Geçerli aralık |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Devir (rpm) | 155 000 | 0,5 | 165 000 | 30 000 | 2 000 | 0 – 250 000 |
| Egzoz sıcaklığı (°C) | 750 | 2,0 | 850 | — | 10 | −40 – 1 200 |
| İtki (N) | 110 | 1,0 | 125 | — | 2 | −20 – 300 |
| Yakıt akışı (ml/dk) | 420 | 1,0 | 480 | — | 8 | 0 – 1 000 |

`kritik_sinir` ve `alt_sinir` isteğe bağlıdır. Sensör denetimi: bağlantı zaman aşımı 0,5 s, art arda
3 geçersiz örnek, 1,0 s donma. Simülatör değerleri küçük bir model turbojet ölçeğinde seçildi (tam
gazda yaklaşık 150 000 rpm, 100 N, 380 ml/dk, EGT 680 °C). Gaz profili, gürültü, senaryo zamanları,
test süresi ve kararlı bölge bekleme süresi de aynı dosyadadır.

## Kayıtlar

Her test kendi klasörüne yazılır:

```
gorev_03/kayitlar/test_20261209_163732_asiri_sicaklik/
├── veri.csv            her sensör örneği
├── olaylar.csv         uyarı, acil durdurma, sensör arızası, yakıt kesme ...
├── ayarlar.toml        testte kullanılan ayar dosyasının kopyası
├── test_bilgisi.json   senaryo, örnekleme hızı, Python sürümü, işletim sistemi
├── rapor.md            özet rapor
└── grafik.png          rapor grafikleri
```

| Dosya | Sütunlar |
| --- | --- |
| `veri.csv` | `zaman` (ISO 8601, ms), `t_s`, `gaz_komutu_yuzde`, `yakit_kesik`, `devir_rpm`, `egzoz_sicakligi_c`, `itki_n`, `yakit_akisi_ml_dk`, `gecersiz_kanallar`, `durum` |
| `olaylar.csv` | `zaman`, `t_s`, `olay`, `kanal`, `deger`, `sinir`, `durum`, `aciklama` |

Olay tipleri: `TEST_BASLADI`, `SINIR_ASIMI`, `SINIR_NORMALE_DONDU`, `ACIL_DURDURMA`,
`KRITIK_SINIR_ASIMI`, `ELLE_ACIL_DURDURMA`, `GECERSIZ_DEGER`, `SENSOR_ARIZASI`, `SENSOR_DONDU`,
`BAGLANTI_KOPTU`, `BAGLANTI_GERI_GELDI`, `YAKIT_KESILDI`, `TEST_BITTI`.

CSV dosyaları virgül ayraçlı, ondalık ayırıcı noktadır; Excel'in Türkçe karakterleri doğru
göstermesi için UTF-8 BOM ile yazılır. Dosyalar satır satır diske yazılır; program beklenmedik
şekilde kapansa da o ana kadarki veri kaybolmaz.

## Özet rapor

Rapor yalnızca test klasöründeki dosyalardan üretilir, bu yüzden `--rapor` ile istenildiği zaman
yeniden üretilebilir. `rapor.md` şunları içerir:

* Test bilgisi: senaryo, kayıt süresi, örnek sayısı, ölçülen örnekleme hızı, en uzun veri boşluğu,
  son durum ve sebebi.
* Tüm test için her kanalın en yüksek değeri, ortalaması, standart sapması (n − 1), sınırları, aşım
  sayısı ve toplam aşım süresi. İstatistiklere yalnızca geçerli örnekler girer.
* Kararlı çalışma istatistikleri: rölanti ve tam gaz için ortalama ± standart sapma. Bir örnek,
  gaz komutu en az 5 s sabit kaldıysa ve devir bölümün ilk 1 s'lik ortalamasının ±%2 (en az 5σ)
  bandındaysa kararlı sayılır. Böylece alev sönmesi gibi bir arızada komut hâlâ tam gaz olsa da
  motorun yavaşladığı süre ortalamaya karışmaz.
* Olay tablosu ve grafikler (dört kanal + gaz komutu paneli).

![Rapor grafiği](docs/rapor_grafik.png)

Turuncu bant UYARI, kırmızı / mor bant ACIL_DURDURMA / GUVENLI_DURUM, taralı alan veri gelmeyen
süre, kırmızı × geçersiz değer, alt paneldeki yeşil alan kararlı bölgedir.

## Testler

```bash
python -m pytest gorev_03/tests -q
```

| Dosya | Kapsam |
| --- | --- |
| `test_ayar_dosyasi.py` | Doğrulama: eksik / bilinmeyen anahtar, tip, aralık, 10 Hz şartı, kritik / alt sınır tutarlılığı, BOM'lu dosya |
| `test_guvenlik_izleme.py` | Durum makinesi: kısa ve süreli aşım, kritik sınır, alt sınır, histerezis, mandal, saçma değer, donmuş sensör, bağlantı kopması, iki saat, elle durdurma |
| `test_motor_simulatoru.py` | Sekiz senaryonun sanal saatle uçtan uca sonucu; normal senaryonun 25 farklı gürültüyle yanlış alarm vermemesi; örnekleme hızı (≥ 10 Hz) |
| `test_ozet_rapor.py` | İstatistiklerin ve kararlı bölgelerin doğruluğu; gerçek iş parçacıklarıyla kayıt + rapor; BAŞLAT oturumu |
| `test_canli_grafik.py` | Canlı grafiğin ekransız çizimi; HAZIR durumu, düğmelerin etkin / pasif hâli, gerçek fare tıklaması |
| `test_komut_satiri.py` | Çıkış kodları, raporun kayıttan yeniden üretilmesi |

Testler Görev 2 testleriyle birlikte de çalışır (`python -m pytest gorev_02/tests gorev_03/tests`).
Bu yüzden `conftest.py` yerine `tests/jet_yardimci.py` kullanılır.

Deponun `.github/workflows/gorev_03_testler.yml` dosyası, Görev 3'e her yüklemede testleri GitHub'ın
Windows ve Linux makinelerinde Python 3.11 ve 3.14 ile çalıştırır. Sonuç deponun **Actions**
sekmesinde ve bu sayfanın başındaki rozette görünür.

## Proje yapısı

```
gorev_03/
├── main.py                  komut satırı, giriş noktası
├── ayarlar.toml             sınırlar ve tüm ayarlar
├── requirements.txt
├── jetmotor/
│   ├── ayarlar.py           ayar dosyası okuma ve doğrulama
│   ├── simulator.py         motor modeli, sensör gürültüsü, arıza senaryoları, 20 Hz iş parçacığı
│   ├── izleme.py            güvenlik izleme durum makinesi
│   ├── toplayici.py         veri toplama döngüsü, canlı grafik tamponu, BAŞLAT oturumu
│   ├── kayit.py             test klasörü, veri ve olay CSV kaydı
│   ├── canli_grafik.py      canlı grafik penceresi, BAŞLAT / ACİL DURDUR düğmeleri
│   ├── rapor.py             özet rapor (rapor.md + grafik.png)
│   └── bicim.py             Türkçe sayı yazımı
├── tests/                   pytest birim testleri (92 test)
├── ornek_kayit/             Windows'ta üretilmiş örnek test kaydı
├── tools/canli_gorsel_uret.py   README'deki canlı pencere görsellerini üretir
└── docs/                    README görselleri
```
