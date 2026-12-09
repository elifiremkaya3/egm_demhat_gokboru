# Görev 2 — İKA Rota Planlama ve Engelden Kaçınma

Bir insansız kara aracının (İKA) ızgara haritada başlangıçtan hedefe engellere
çarpmadan gitmesini sağlayan yazılım ve ultrasonik sensörle engelden kaçan ESP32
aracı.

| Madde | İçerik | Dosya |
| --- | --- | --- |
| 01 | 20×20 ızgara harita, engeller CSV veya JSON'dan | `ika/grid_map.py`, `maps/` |
| 02 | A* ile en kısa rota + harita/rota çizimi | `ika/astar.py`, `ika/visualize.py` |
| 03 | Adım adım simülasyon, yeni engelde dur + yeniden planla; araç yoldayken tıklayarak engel ekleme | `ika/simulator.py`, `ika/live.py` |
| 04 | Telemetri paketi (konum, yön, hız, batarya, durum kodu) | `ika/telemetry.py` |
| 05 | ESP32 engelden kaçan araç + Wokwi devresi; aynı telemetri paketini gönderir | `esp32_engelden_kacan_arac/` |
| Ek | BAŞLAT düğmeli harita düzenleyici | `ika/editor.py` |

## Kurulum ve çalıştırma

Python 3.9 veya üstü gerekir.

```bash
pip install -r requirements.txt
python main.py                 # harita düzenleyici açılır; BAŞLAT'a basınca simülasyon çalışır
python -m pytest -q            # 107 birim testi
```

### Harita düzenleyici

`python main.py` önce düzenleyici penceresini açar. Simülasyon **BAŞLAT** düğmesine
basılmadan başlamaz.

![Harita düzenleyici](docs/duzenleyici.png)

| Mod / düğme | Ne yapar |
| --- | --- |
| Engel çiz / sil | Hücreye tıkla: engel ekler veya siler. Sol tıkla sürükle: duvar çizer. Sağ tıkla sürükle: siler |
| Başlangıç (S) taşı | Tıklanan hücre aracın başlangıç konumu olur |
| Hedef (G) taşı | Tıklanan hücre hedef olur |
| Dinamik engel ekle / sil | Tıklanan hücreye, simülasyonun "Dinamik engel adımı" kutusundaki adımında belirecek engel koyar |
| ▶ BAŞLAT (veya Enter) | Simülasyonu bu ayarlarla başlatır. Hedefe rota yoksa başlatmaz ve uyarır |
| Rastgele engel | Yolu olan rastgele bir harita üretir |
| Temizle | Bütün engelleri kaldırır |
| Sıfırla | Dosyadan yüklenen ilk haritaya döner |
| Kaydet | `maps/harita_kullanici.csv`, `.json` ve `maps/dinamik_engeller_kullanici.json` dosyalarına yazar |

Her değişiklikte A* yeniden çalışır ve en kısa rota mavi kesikli çizgiyle anında
güncellenir.

### Canlı simülasyon: araç yoldayken engel ekleme

BAŞLAT'a basınca simülasyon önceden hesaplanmaz, adım adım canlı çalışır:

* **Haritaya sol tık:** o hücrede bir sonraki adımda yeni engel belirir.
* Araç engeli sensörüyle görünce (3 hücre menzil + görüş hattı) **durur**: kırmızı
  "ENGEL ALGILANDI — ARAÇ DURDU" bandı çıkar, rotayı kesen engel **X** ile işaretlenir.
* Bir sonraki adımda A* aracın bulunduğu hücreden yeniden çalışır: eski rota **gri**,
  yeni rota **mavi** çizilir. Durma ve yeniden planlama kareleri ekranda daha uzun kalır.
* **Boşluk** tuşu veya **Duraklat** düğmesi: simülasyonu durdurup engeli rahatça koymak için.
* Hedefe yol kalmazsa araç `ROTA_YOK` durumunda güvenli şekilde bekler.

![Canlı engel ekleme](docs/canli_engel_durdu.png)

Sensör duvarın arkasını göremez: araç ile engel arasındaki düz çizgiyi başka bir engel
kesiyorsa engel fark edilmez; araç köşeyi dönünce görür.

Simülasyon penceresi kapanınca çıktılar kaydedilir ve düzenleyiciye dönülür; programdan çıkmak
için düzenleyici penceresini kapatın. Kaydettiğiniz haritayla tekrar açmak için:

```bash
python main.py --map maps/harita_kullanici.csv --events maps/dinamik_engeller_kullanici.json
```

### Diğer seçenekler

```bash
python main.py --gif                               # düzenleyici modunda GIF de üret
python main.py --diagonal                          # 8 komşuluk (çapraz hareket)
python main.py --sensor-range 2                    # sensör menzili (hücre, görüş hattıyla)
python main.py --no-editor                         # düzenleyicisiz, doğrudan çalıştır (GIF dahil)
python main.py --no-editor --live                  # düzenleyicisiz + canlı pencere
python main.py --no-editor --start 0,19 --goal 19,0 --events ""
```

`--no-editor` modunda çıkış kodu: hedefe ulaşıldıysa `0`, ulaşılamadıysa `1`, girdi
hatasında `2`.

### Üretilen çıktılar (`outputs/`)

| Dosya | İçerik |
| --- | --- |
| `1_ilk_rota.png` | Harita, A* rotası, A*'ın incelediği hücreler |
| `2_yeniden_planlama_N.png` | Her yeniden planlama anı: eski rota, yeni rota, rotayı kesen engel |
| `3_simulasyon_sonucu.png` | Gidilen yol, ilk plan, durma noktaları |
| `simulasyon.gif` | Adım adım animasyon (`--no-editor` modunda veya `--gif` ile) |
| `telemetri_log.csv` | Her adımın telemetri paketi (okunabilir + onaltılık) |
| `telemetri_paketleri.bin` | Ham telemetri bayt akışı (27 bayt × adım sayısı) |

## Dosya formatları

**Koordinatlar:** hücre `(x, y)`; `x` sütun (soldan sağa, doğu), `y` satır (yukarıdan aşağı, güney).

**CSV** — her satır haritanın bir satırı; `0` serbest, `1` engel, `S` başlangıç, `G` hedef;
`#` ile başlayan satır yorum; ayraç `,` `;` veya boşluk.

**JSON**
```json
{ "width": 20, "height": 20, "cell_size_m": 1.0,
  "start": [0, 0], "goal": [19, 19],
  "obstacles": [[4, 1], [5, 1]] }
```

**Dinamik engel olayları** (`maps/dinamik_engeller.json`)
```json
{ "events": [ { "step": 12, "cells": [[10, 9], [11, 9]], "note": "koridora devrilen ağaç" } ] }
```
`step`: engelin dünyada belirdiği adım. Araç engeli sensör menziline girince algılar.

Harita dosyalarını yeniden üretmek için: `python tools/harita_uret.py`

## Telemetri paketi (27 bayt, little-endian)

| Ofset | Boyut | Alan | Tip | Birim |
| --- | --- | --- | --- | --- |
| 0 | 2 | Senkron | uint8[2] | 0xAA 0x55 |
| 2 | 1 | Protokol sürümü | uint8 | 1 |
| 3 | 1 | Mesaj tipi | uint8 | 0x01 |
| 4 | 1 | Araç kimliği | uint8 | 1..255 |
| 5 | 2 | Sıra numarası | uint16 | — |
| 7 | 4 | Zaman damgası | uint32 | ms |
| 11 | 4 | Konum X | float32 | m |
| 15 | 4 | Konum Y | float32 | m |
| 19 | 2 | Yön | uint16 | 0,01° (0 = kuzey, saat yönü) |
| 21 | 2 | Hız | uint16 | 0,01 m/s |
| 23 | 1 | Batarya | uint8 | % (255 = bilinmiyor) |
| 24 | 1 | Durum kodu | uint8 | 0..7 |
| 25 | 2 | CRC-16/CCITT-FALSE | uint16 | bayt 2..24 üzerinden |

Durum kodları: 0 BEKLEMEDE · 1 HAREKET · 2 ENGEL_DURDU · 3 ROTA_HESAPLANIYOR ·
4 HEDEFE_ULASTI · 5 ROTA_YOK · 6 KACIS_MANEVRASI · 7 ARIZA

## Madde 05 — ESP32 engelden kaçan araç

**Wokwi simülasyonu:** <https://wokwi.com/projects/482876081386606593>

### Wokwi'de çalıştırma (yaklaşık 2 dakika)

1. <https://wokwi.com> adresinde oturum açın, **New Project → ESP32** seçin.
2. `sketch.ino` sekmesinin içeriğini `esp32_engelden_kacan_arac/sketch.ino` ile değiştirin.
3. `diagram.json` sekmesinin içeriğini `esp32_engelden_kacan_arac/diagram.json` ile değiştirin.
4. **Save** ile kaydedin; adres çubuğundaki `https://wokwi.com/projects/...` linkini rapora ekleyin.
5. Yeşil ▶ ile başlatın. HC-SR04'e tıklayıp mesafe kaydırıcısını değiştirin:
   * 100 cm → iki yeşil LED yanar (ileri).
   * 20 cm → LED'ler söner (fren), sonra iki kırmızı (geri), sonra sol yeşil + sağ kırmızı (sağa dönüş).
     Yön değiştiren motorun LED'i yumuşak kalkış (rampa) nedeniyle yaklaşık 0,1 s gecikmeyle değişir.
   * 30 cm → dönüş sürer (histerezis: 25 cm'de durur, 40 cm'de ilerler).
   * 3 saniyeden uzun engel → manevra tekrarlanır.
   * Seri monitörde her durum değişikliği ve durum kodu görünür.
   * `TLM AA 55 ...` satırları Madde 04'teki 27 baytlık telemetri paketidir (500 ms'de bir).
     ESP32 aynı paketi ikili olarak UART2'den (TX = GPIO17) telemetri modemine de gönderir.
     Konum ve yön sensörü olmadığı için bu alanlar 0, batarya ölçülmediği için 255
     (bilinmiyor), hız komut edilen PWM'den tahmin edilir (PWM 255 = 0,5 m/s varsayımı).

Wokwi'de hazır DC motor ve L298N parçası olmadığı için sürücünün IN1–IN4 girişleri
LED ile gösterilmiştir. Kod, gerçek L298N bağlantısıyla birebir aynıdır.

| LED | Pin | Anlamı |
| --- | --- | --- |
| SOL ILERI (yeşil) | GPIO32 = IN1 | Sol motor ileri |
| SOL GERI (kırmızı) | GPIO33 = IN2 | Sol motor geri |
| SAG ILERI (yeşil) | GPIO26 = IN3 | Sağ motor ileri |
| SAG GERI (kırmızı) | GPIO27 = IN4 | Sağ motor geri |

### Gerçek donanım bağlantısı (ESP32 + L298N)

| ESP32 | Bağlandığı yer | Not |
| --- | --- | --- |
| GPIO4 | HC-SR04 TRIG | |
| GPIO18 | HC-SR04 ECHO | **Gerilim bölücü şart** (ECHO 5 V, ESP32 3,3 V): ECHO–1 kΩ–GPIO18–2 kΩ–GND |
| 5V (VIN) | HC-SR04 VCC | |
| GPIO25 | L298N ENA | Sol motor PWM (ENA köprü jumper'ı çıkarılmalı) |
| GPIO32 / GPIO33 | L298N IN1 / IN2 | Sol motor yön |
| GPIO13 | L298N ENB | Sağ motor PWM (ENB jumper'ı çıkarılmalı) |
| GPIO26 / GPIO27 | L298N IN3 / IN4 | Sağ motor yön |
| GND | L298N GND, HC-SR04 GND, batarya (−) | **Ortak toprak şart** |
| ENA, ENB → GND | 10 kΩ pull-down direnç | Açılışta pinler boştayken motor seğirmesin |

L298N'in 12V girişine motor bataryası bağlanır. L298N transistör köprüsü yaklaşık 2 V
düşürdüğü için motorlar batarya geriliminden düşük gerilim görür.

**ESP32'ye özgü kısıtlar ve alınan önlemler**

| Kısıt | Önlem |
| --- | --- |
| GPIO 3,3 V, HC-SR04 ECHO 5 V | ECHO'ya gerilim bölücü. L298N 2,3 V üstünü HIGH saydığı için 3,3 V çıkış yeterli |
| Açılışta sorun çıkaran pinler | 0, 2, 5, 12, 15 (strapping), 6–11 (flash), 14 (açılışta sinyal basar), 34–39 (yalnız giriş) kullanılmadı |
| Açılışta pinler `setup()`'a kadar boşta | ENA/ENB'ye 10 kΩ pull-down; `setup()` önce motor pinlerini ayarlar |
| Motor kalkış akımı gerilimi düşürüp ESP32'yi resetleyebilir (brownout) | Yazılımda yumuşak kalkış (PWM 2 adım/ms); fren anında. Donanımda ESP32 ayrı regülatörden beslenir, L298N beslemesine 470–1000 µF + 100 nF kondansatör |
| `pulseIn` yankıyı beklerken döngüyü 40 ms'ye kadar durdurur | ESP32'de ECHO kesmeyle ölçülür; döngü yalnızca 12 µs'lik tetik darbesi kadar durur |
| WiFi açıkken ADC2 pinleri `analogRead` yapamaz | Koddaki ADC2 pinleri yalnız dijital/PWM çıkış. Batarya ölçümü eklenecekse GPIO34/35/36/39 (ADC1) kullanılmalı |
| Aynı pinde LEDC (PWM) ve `digitalWrite` karışması | EN pinlerine yalnız `analogWrite`, IN pinlerine yalnız `digitalWrite` |
| `millis()` 49,7 günde taşar | Tüm zaman karşılaştırmaları çıkarma ile (`now - last`), taşmada bozulmaz |

### Tinkercad alternatifi (Arduino Uno + L293D)

Tinkercad'de ESP32 yoktur. Aynı `sketch.ino` Uno için otomatik olarak aşağıdaki pinlerle derlenir:

| Uno | L293D / HC-SR04 |
| --- | --- |
| D5 | L293D pin 1 (EN1,2) |
| D4 / D7 | L293D pin 2 (IN1) / pin 7 (IN2) |
| D6 | L293D pin 9 (EN3,4) |
| D8 / D9 | L293D pin 10 (IN3) / pin 15 (IN4) |
| D12 / D11 | HC-SR04 TRIG / ECHO |
| 5V | L293D pin 16 (VCC1), HC-SR04 VCC |
| Motor bataryası | L293D pin 8 (VCC2) |
| GND | L293D pin 4, 5, 12, 13; HC-SR04 GND |

Sol motor L293D pin 3–6, sağ motor pin 11–14 arasına bağlanır.

### Masaüstü testi

Durum makinesi, sahte Arduino ortamıyla bilgisayarda test edilir. Test hem ESP32'nin
kesmeyle ölçüm modunda hem Uno'nun `pulseIn` modunda çalışır (her modda 36 kontrol).
ESP32'nin ürettiği telemetri paketleri `tests/test_esp32_telemetry.py` ile Python
çözücüsünde de doğrulanır (g++ yoksa bu test atlanır):

```bash
cd esp32_engelden_kacan_arac/host_test
./run_tests.sh
```

## Proje yapısı

```
ika_rota_planlama/
├── main.py                      giriş noktası: düzenleyici → BAŞLAT → simülasyon
├── ika/
│   ├── grid_map.py              harita modeli, CSV/JSON yükleyiciler
│   ├── astar.py                 A* (+ test için Dijkstra referansı)
│   ├── simulator.py             adım adım simülasyon, yeniden planlama
│   ├── telemetry.py             telemetri paketi, CRC-16, akış ayrıştırıcı
│   ├── visualize.py             PNG/GIF görselleştirme, ortak kare çizimi
│   ├── editor.py                BAŞLAT düğmeli harita düzenleyici
│   └── live.py                  canlı simülasyon: tıklayarak engel ekleme
├── maps/                        harita (CSV + JSON) ve dinamik engel olayları
├── tests/                       pytest birim testleri (107 test)
├── tools/harita_uret.py         CSV ve JSON haritayı tek kaynaktan üretir
├── outputs/                     üretilen görseller ve telemetri kayıtları
├── docs/                        README görselleri
└── esp32_engelden_kacan_arac/
    ├── sketch.ino               ESP32 / Uno kodu
    ├── diagram.json             Wokwi devresi
    └── host_test/               masaüstü test düzeneği
```
