/*
 * Görev 2 / Madde 05 — Ultrasonik sensörle engelden kaçan iki motorlu araç
 *
 * Kart     : ESP32 DevKitC (Wokwi). Aynı kod Arduino Uno'da da derlenir (Tinkercad).
 * Donanım  : HC-SR04 ultrasonik sensör, L298N (veya L293D) çift H-köprüsü, 2 DC motor
 *
 * Davranış : İLERİ -> (engel < 25 cm) -> DUR (300 ms fren) -> GERİ (400 ms)
 *            -> DÖN (yerinde sağa; yol >= 40 cm açılınca) -> İLERİ
 *
 * Tasarım notları
 *  - ESP32'de ECHO darbesi kesmeyle (interrupt) ölçülür. Döngü yankıyı beklemez;
 *    yalnızca 12 µs'lik tetik darbesi kadar durur. Uno'da (Tinkercad) ECHO pini kesme
 *    desteklemediği için pulseIn kullanılır (en çok 40 ms bekler).
 *  - delay() yok: tüm zamanlama millis() ile yapılır. Zaman karşılaştırmaları çıkarma
 *    ile yapıldığı için millis() taşması (49,7 gün) sorun çıkarmaz.
 *  - Ölçüm 60 ms'de bir yapılır (HC-SR04 veri sayfası: ölçüm aralığı >= 60 ms).
 *  - Son 3 ölçümün medyanı kullanılır: tek bir hatalı yankı aracı durdurmaz.
 *  - Histerezis: 25 cm'de durur, ancak 40 cm boşluk görünce ilerler (titreşim olmaz).
 *  - Yumuşak kalkış: PWM milisaniyede en çok 2 adım değişir (0 -> 200 yaklaşık 100 ms).
 *    Motorların kalkış ve yön değiştirme akımı sınırlanır; ESP32'nin gerilim düşüşüyle
 *    resetlenme (brownout) riski azalır. Fren her zaman anında uygulanır.
 *  - Yankı hiç gelmezse (kablo kopuk / sensör arızalı) üst üste 5 ölçümden sonra
 *    ARIZA durumuna geçilir ve motorlar durdurulur. Kör sürüş yapılmaz.
 *  - Durum kodları Python telemetri tablosuyla aynıdır (ika/telemetry.py: Status).
 *  - Telemetri: 500 ms'de bir Madde 04'teki 27 baytlık paket üretilir. ESP32'de ikili
 *    olarak UART2'den (TX = GPIO17) telemetri modemine gönderilir; seri monitöre de
 *    "TLM AA 55 ..." satırı olarak onaltılık yazılır. Paket Python'daki
 *    TelemetryPacket.decode() ile bayt bayt aynı biçimdedir.
 *
 * Gerçek donanım uyarıları
 *  1) HC-SR04 ECHO çıkışı 5 V, ESP32 girişleri 3,3 V'tur: ECHO ile GPIO18 arasına
 *     gerilim bölücü (1 kΩ seri, 2 kΩ GND'ye) konmalıdır.
 *  2) ENA ve ENB'den GND'ye 10 kΩ pull-down direnç konmalıdır. ESP32 açılırken pinler
 *     setup() çalışana kadar boştadır; L298N boştaki girişi HIGH görüp motoru
 *     döndürebilir.
 *  3) ESP32 motor bataryasından ayrı bir regülatörle beslenmeli, L298N beslemesine
 *     470–1000 µF elektrolitik + 100 nF seramik kondansatör konmalıdır.
 *  4) Batarya gerilimi ölçülecekse ADC1 pini (GPIO34/35/36/39) kullanılmalıdır.
 *     ADC2 pinleri (0, 2, 4, 12–15, 25–27) WiFi açıkken analogRead yapamaz.
 *     Bu koddaki ADC2 pinleri yalnızca dijital/PWM çıkış olarak kullanılıyor.
 */

#include <Arduino.h>

// ECHO ölçüm yöntemi: ESP32'de kesme, diğer kartlarda pulseIn.
#ifndef USE_ECHO_INTERRUPT
#if defined(ARDUINO_ARCH_ESP32)
#define USE_ECHO_INTERRUPT 1
#else
#define USE_ECHO_INTERRUPT 0
#endif
#endif

#ifndef IRAM_ATTR  // ESP32 dışındaki kartlarda tanımsızdır
#define IRAM_ATTR
#endif

// ------------------------------------------------------------ Pin haritası
#if defined(ARDUINO_ARCH_ESP32)
const uint8_t PIN_TRIG = 4;
const uint8_t PIN_ECHO = 18;
const uint8_t PIN_IN1  = 32;  // Sol motor yön A
const uint8_t PIN_IN2  = 33;  // Sol motor yön B
const uint8_t PIN_ENA  = 25;  // Sol motor PWM (hız)
const uint8_t PIN_IN3  = 26;  // Sağ motor yön A
const uint8_t PIN_IN4  = 27;  // Sağ motor yön B
const uint8_t PIN_ENB  = 13;  // Sağ motor PWM (hız)
#else                         // Arduino Uno (Tinkercad, L293D)
const uint8_t PIN_TRIG = 12;
const uint8_t PIN_ECHO = 11;
const uint8_t PIN_IN1  = 4;
const uint8_t PIN_IN2  = 7;
const uint8_t PIN_ENA  = 5;   // PWM pini
const uint8_t PIN_IN3  = 8;
const uint8_t PIN_IN4  = 9;
const uint8_t PIN_ENB  = 6;   // PWM pini
#endif

// ------------------------------------------------------------ Ayarlar
const uint16_t STOP_CM      = 25;   // bu mesafenin altında engel var say ve dur
const uint16_t CLEAR_CM     = 40;   // dönüşten çıkmak için gereken boşluk (histerezis)
const uint16_t MAX_RANGE_CM = 400;  // HC-SR04 ölçüm üst sınırı

const int16_t PWM_CRUISE       = 200;  // 0..255
const int16_t PWM_REVERSE      = 160;
const int16_t PWM_TURN         = 170;
const int16_t RAMP_STEP_PER_MS = 2;    // yumuşak kalkış: ms başına en çok PWM değişimi

const uint32_t STOP_MS           = 300;     // fren süresi
const uint32_t REVERSE_MS        = 400;     // geri gelme süresi
const uint32_t MIN_TURN_MS       = 350;     // en az dönüş süresi (medyan tazelensin)
const uint32_t MAX_TURN_MS       = 3000;    // bu sürede yol açılmazsa tekrar geri gel
const uint32_t MEASURE_PERIOD_MS = 60;      // ölçüm aralığı
const uint32_t ECHO_TIMEOUT_US   = 40000UL; // ~6,9 m; boş alanda gelen ~38 ms'lik darbeyi de kapsar
const uint8_t  FAULT_LIMIT       = 5;       // üst üste yankısız ölçüm sınırı

const uint32_t TELEMETRY_PERIOD_MS = 500;   // telemetri paketi aralığı (2 Hz)
const uint8_t  VEHICLE_ID          = 2;     // simülasyondaki İKA = 1, bu araç = 2
const float    V_MAX_MPS           = 0.5f;  // PWM 255'teki tahmini hız (varsayım, ölçülmedi)
const uint8_t  TELEMETRY_SIZE      = 27;

// ------------------------------------------------------------ Durum makinesi
enum class State : uint8_t { Init, Forward, Stop, Reverse, Turn, Fault };

// Fonksiyon bildirimleri. Arduino ön işlemcisinin özel tipli (State) fonksiyonlar
// için ürettiği prototiplerin tip tanımından önce düşmesi sorununu önler.
uint8_t     statusCode(State s);
const char* stateName(State s);
void        applyMotors(State s);
void        enterState(State s, uint32_t now, const char* why);

// Telemetri durum kodu (Python ika/telemetry.py ile aynı tablo)
uint8_t statusCode(State s) {
  switch (s) {
    case State::Init:    return 0;  // BEKLEMEDE
    case State::Forward: return 1;  // HAREKET
    case State::Stop:    return 2;  // ENGEL_DURDU
    case State::Reverse: return 6;  // KACIS_MANEVRASI
    case State::Turn:    return 6;  // KACIS_MANEVRASI
    case State::Fault:   return 7;  // ARIZA
  }
  return 7;
}

const char* stateName(State s) {
  switch (s) {
    case State::Init:    return "BASLANGIC";
    case State::Forward: return "ILERI";
    case State::Stop:    return "DUR";
    case State::Reverse: return "GERI";
    case State::Turn:    return "DON";
    case State::Fault:   return "ARIZA";
  }
  return "?";
}

State    state        = State::Init;
uint32_t stateSince   = 0;
uint16_t samples[3]   = {0, 0, 0};
uint8_t  sampleCount  = 0;
uint8_t  sampleIdx    = 0;
uint8_t  invalidCount = 0;
uint16_t distanceCm   = MAX_RANGE_CM;  // filtrelenmiş mesafe
bool     distanceOk   = false;         // 3 geçerli ölçüm toplandı mı
uint32_t lastMeasure  = 0;
uint32_t lastTelemetry = 0;
uint16_t telemetrySeq = 0;
uint32_t lastRampMs   = 0;
int16_t  targetL      = 0;             // hedef PWM (işaretli: + ileri, - geri)
int16_t  targetR      = 0;
int16_t  speedL       = 0;             // sürücüye uygulanan PWM
int16_t  speedR       = 0;

// ------------------------------------------------------------ Motor sürücü
int16_t clampPwm(int16_t v) { return v > 255 ? 255 : (v < -255 ? -255 : v); }

// speed > 0 ileri, < 0 geri, 0 fren.
// L298N doğruluk tablosu: EN=H ve IN1=IN2 -> hızlı fren (motor uçları kısa devre).
void setMotor(uint8_t en, uint8_t inA, uint8_t inB, int16_t speed) {
  if (speed > 0) {
    digitalWrite(inA, HIGH);
    digitalWrite(inB, LOW);
    analogWrite(en, speed);
  } else if (speed < 0) {
    digitalWrite(inA, LOW);
    digitalWrite(inB, HIGH);
    analogWrite(en, -speed);
  } else {
    digitalWrite(inA, LOW);
    digitalWrite(inB, LOW);
    analogWrite(en, 255);
  }
}

void writeMotors() {
  setMotor(PIN_ENA, PIN_IN1, PIN_IN2, speedL);
  setMotor(PIN_ENB, PIN_IN3, PIN_IN4, speedR);
}

// Hedef hızı ayarlar. Fren (0) anında uygulanır; hızlanma ve yön değişimi
// updateRamp() ile yumuşak yapılır.
void drive(int16_t left, int16_t right) {
  targetL = clampPwm(left);
  targetR = clampPwm(right);
  if (targetL == 0) speedL = 0;
  if (targetR == 0) speedR = 0;
  writeMotors();
}

int16_t approach(int16_t cur, int16_t target, int16_t step) {
  if (cur < target) return (target - cur > step) ? (int16_t)(cur + step) : target;
  if (cur > target) return (cur - target > step) ? (int16_t)(cur - step) : target;
  return cur;
}

void updateRamp(uint32_t now) {
  const uint32_t dt = now - lastRampMs;
  if (dt == 0) return;
  lastRampMs = now;
  uint32_t s = dt * (uint32_t)RAMP_STEP_PER_MS;
  if (s > 510) s = 510;
  const int16_t step = (int16_t)s;
  const int16_t newL = approach(speedL, targetL, step);
  const int16_t newR = approach(speedR, targetR, step);
  if (newL != speedL || newR != speedR) {
    speedL = newL;
    speedR = newR;
    writeMotors();
  }
}

void applyMotors(State s) {
  switch (s) {
    case State::Forward: drive(PWM_CRUISE, PWM_CRUISE);     break;
    case State::Reverse: drive(-PWM_REVERSE, -PWM_REVERSE); break;
    case State::Turn:    drive(PWM_TURN, -PWM_TURN);        break;  // yerinde sağa dönüş
    default:             drive(0, 0);                       break;  // Init, Stop, Fault: fren
  }
}

// ------------------------------------------------------------ Sensör
#if USE_ECHO_INTERRUPT
volatile uint32_t echoRiseUs  = 0;
volatile uint32_t echoWidthUs = 0;
volatile bool     echoHigh    = false;
volatile bool     echoDone    = false;
bool              measuring   = false;

// ECHO kenar kesmesi. Yükselen kenarda zamanı kaydeder, düşen kenarda darbe genişliğini
// yazıp echoDone bayrağını kaldırır. Ana döngü bayrağı görüp yeni ölçüm başlatana kadar
// ISR genişliği tekrar yazmaz; bu el sıkışma kritik bölge gerektirmeden tutarlı okuma sağlar.
void IRAM_ATTR onEchoEdge() {
  const uint32_t t = micros();
  if (digitalRead(PIN_ECHO) == HIGH) {
    echoRiseUs = t;
    echoHigh = true;
  } else if (echoHigh && !echoDone) {
    echoWidthUs = t - echoRiseUs;
    echoHigh = false;
    echoDone = true;
  }
}
#endif

void sendTrigger() {
  digitalWrite(PIN_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(PIN_TRIG, HIGH);
  delayMicroseconds(10);  // en az 10 µs tetik darbesi
  digitalWrite(PIN_TRIG, LOW);
}

// Darbe süresini cm'ye çevirir. Dönüş: 2..400 cm; yankı yok / zaman aşımı ise 0.
uint16_t pulseToCm(unsigned long us) {
  if (us == 0 || us > ECHO_TIMEOUT_US) return 0;
  unsigned long cm = (us + 29) / 58;         // HC-SR04: cm = darbe süresi (µs) / 58
  if (cm < 2) cm = 2;
  if (cm > MAX_RANGE_CM) cm = MAX_RANGE_CM;  // menzil dışı = "yol açık"
  return (uint16_t)cm;
}

uint16_t median3(uint16_t a, uint16_t b, uint16_t c) {
  if (a > b) { uint16_t t = a; a = b; b = t; }
  if (b > c) { b = c; }
  return a > b ? a : b;
}

void acceptSample(uint16_t cm) {
  if (cm == 0) {
    if (invalidCount < 255) invalidCount++;
    return;
  }
  invalidCount = 0;
  samples[sampleIdx] = cm;
  sampleIdx = (uint8_t)((sampleIdx + 1) % 3);
  if (sampleCount < 3) sampleCount++;
  if (sampleCount == 3) {
    distanceCm = median3(samples[0], samples[1], samples[2]);
    distanceOk = true;
  }
}

void updateSensor(uint32_t now) {
#if USE_ECHO_INTERRUPT
  if (measuring && echoDone) {  // kesme ölçümü tamamladı
    measuring = false;
    acceptSample(pulseToCm(echoWidthUs));
  }
  if (now - lastMeasure < MEASURE_PERIOD_MS) return;
  lastMeasure = now;
  if (measuring) acceptSample(0);  // bir periyot içinde yankı gelmedi
  echoHigh = false;
  echoDone = false;
  measuring = true;
  sendTrigger();
#else
  if (now - lastMeasure < MEASURE_PERIOD_MS) return;
  lastMeasure = now;
  sendTrigger();
  acceptSample(pulseToCm(pulseIn(PIN_ECHO, HIGH, ECHO_TIMEOUT_US)));
#endif
}

// ------------------------------------------------------------ Raporlama
// sol/sag: hedef PWM değeri (+ ileri, - geri). Uygulanan değer yumuşak kalkışla buna yaklaşır.
void report(uint32_t now, const char* event) {
  char buf[112];
  char dist[8];
  if (distanceOk) snprintf(dist, sizeof(dist), "%u", (unsigned)distanceCm);
  else            snprintf(dist, sizeof(dist), "---");
  snprintf(buf, sizeof(buf), "t=%lu ms | DURUM=%u %-9s | mesafe=%s cm | sol=%d sag=%d%s%s",
           (unsigned long)now, (unsigned)statusCode(state), stateName(state), dist,
           (int)targetL, (int)targetR, event ? " | " : "", event ? event : "");
  Serial.println(buf);
}

// ------------------------------------------------------------ Telemetri (Madde 04 paketi)
// Python ika/telemetry.py ile bayt bayt aynı 27 baytlık paket (little-endian):
//   0 senkron AA 55 | 2 sürüm | 3 mesaj tipi | 4 araç kimliği | 5 sıra no (u16)
//   7 zaman ms (u32) | 11 X m (f32) | 15 Y m (f32) | 19 yön 0,01° (u16)
//   21 hız cm/s (u16) | 23 batarya % (u8) | 24 durum kodu (u8) | 25 CRC-16 (u16)
// Bu araçta konum ve yön sensörü olmadığından X, Y ve yön 0 gönderilir; hız komut
// edilen PWM'den tahmin edilir; batarya ölçülmediği için 255 (bilinmiyor) gönderilir.
uint16_t crc16Ccitt(const uint8_t* data, uint8_t len) {
  uint16_t crc = 0xFFFF;  // CRC-16/CCITT-FALSE: poly 0x1021, başlangıç 0xFFFF
  for (uint8_t i = 0; i < len; i++) {
    crc ^= (uint16_t)(data[i] << 8);
    for (uint8_t b = 0; b < 8; b++) {
      crc = (crc & 0x8000) ? (uint16_t)((crc << 1) ^ 0x1021) : (uint16_t)(crc << 1);
    }
  }
  return crc;
}

void putU16(uint8_t* p, uint16_t v) {
  p[0] = (uint8_t)(v & 0xFF);
  p[1] = (uint8_t)(v >> 8);
}

void putU32(uint8_t* p, uint32_t v) {
  for (uint8_t i = 0; i < 4; i++) p[i] = (uint8_t)(v >> (8 * i));
}

void putF32(uint8_t* p, float f) {  // IEEE 754 float32, little-endian
  uint32_t u;
  memcpy(&u, &f, sizeof(u));
  putU32(p, u);
}

void buildTelemetry(uint8_t* pkt, uint32_t now) {
  pkt[0] = 0xAA;
  pkt[1] = 0x55;
  pkt[2] = 1;           // protokol sürümü
  pkt[3] = 0x01;        // mesaj tipi: telemetri
  pkt[4] = VEHICLE_ID;
  putU16(pkt + 5, telemetrySeq++);
  putU32(pkt + 7, now);
  putF32(pkt + 11, 0.0f);  // konum X: sensör yok
  putF32(pkt + 15, 0.0f);  // konum Y: sensör yok
  putU16(pkt + 19, 0);     // yön: pusula yok
  int16_t lin = (int16_t)((speedL + speedR) / 2);  // yerinde dönüşte 0
  if (lin < 0) lin = (int16_t)(-lin);
  putU16(pkt + 21, (uint16_t)((float)lin * (V_MAX_MPS * 100.0f) / 255.0f + 0.5f));
  pkt[23] = 255;           // batarya ölçülmüyor
  pkt[24] = statusCode(state);
  putU16(pkt + 25, crc16Ccitt(pkt + 2, 23));
}

void sendTelemetry(uint32_t now) {
  uint8_t pkt[TELEMETRY_SIZE];
  buildTelemetry(pkt, now);
#if defined(ARDUINO_ARCH_ESP32)
  Serial2.write(pkt, TELEMETRY_SIZE);  // telemetri modemi: ikili paket (UART2)
#endif
  static const char HEXCHARS[] = "0123456789ABCDEF";
  char line[4 + 3 * TELEMETRY_SIZE];
  line[0] = 'T';
  line[1] = 'L';
  line[2] = 'M';
  for (uint8_t i = 0; i < TELEMETRY_SIZE; i++) {
    line[3 + 3 * i] = ' ';
    line[4 + 3 * i] = HEXCHARS[pkt[i] >> 4];
    line[5 + 3 * i] = HEXCHARS[pkt[i] & 0x0F];
  }
  line[3 + 3 * TELEMETRY_SIZE] = '\0';
  Serial.println(line);  // seri monitör: okunabilir onaltılık kopya
}

void enterState(State s, uint32_t now, const char* why) {
  state = s;
  stateSince = now;
  applyMotors(s);
  report(now, why);
}

// ------------------------------------------------------------ Kontrol
void updateStateMachine(uint32_t now) {
  const uint32_t t = now - stateSince;

  if (invalidCount >= FAULT_LIMIT && state != State::Fault) {
    sampleCount = 0;  // eski ölçümler bayat: arıza sonrası 3 taze ölçüm iste
    distanceOk = false;
    enterState(State::Fault, now, "sensor yanit vermiyor -> motorlar durduruldu");
    return;
  }

  switch (state) {
    case State::Init:
    case State::Fault:
      if (distanceOk) {
        if (distanceCm < STOP_CM) enterState(State::Stop, now, "engel var");
        else                      enterState(State::Forward, now, "sensor hazir, yol acik");
      }
      break;

    case State::Forward:
      if (distanceCm < STOP_CM) enterState(State::Stop, now, "ENGEL ALGILANDI");
      break;

    case State::Stop:
      if (t >= STOP_MS) enterState(State::Reverse, now, "geri geliyor");
      break;

    case State::Reverse:
      if (t >= REVERSE_MS) enterState(State::Turn, now, "donuyor");
      break;

    case State::Turn:
      if (t >= MIN_TURN_MS && distanceCm >= CLEAR_CM) {
        enterState(State::Forward, now, "yol acildi");
      } else if (t >= MAX_TURN_MS) {
        enterState(State::Stop, now, "yol acilmadi, manevra tekrarlaniyor");
      }
      break;
  }
}

void setup() {
  // Önce motor pinleri: açılışta motorlar mümkün olan en kısa sürede kontrol altına alınır
  // (asıl koruma ENA/ENB üzerindeki 10 kΩ pull-down dirençleridir).
  const uint8_t dirPins[] = {PIN_IN1, PIN_IN2, PIN_IN3, PIN_IN4};
  for (uint8_t p : dirPins) {
    pinMode(p, OUTPUT);
    digitalWrite(p, LOW);
  }
  pinMode(PIN_ENA, OUTPUT);
  pinMode(PIN_ENB, OUTPUT);
  analogWrite(PIN_ENA, 0);
  analogWrite(PIN_ENB, 0);

  pinMode(PIN_TRIG, OUTPUT);
  digitalWrite(PIN_TRIG, LOW);
  pinMode(PIN_ECHO, INPUT);
#if USE_ECHO_INTERRUPT
  attachInterrupt(digitalPinToInterrupt(PIN_ECHO), onEchoEdge, CHANGE);
#endif

  Serial.begin(115200);
#if defined(ARDUINO_ARCH_ESP32)
  Serial2.begin(57600, SERIAL_8N1, 16, 17);  // telemetri modemi (RX = GPIO16, TX = GPIO17)
#endif
  Serial.println("IKA engelden kacan arac - Gorev 2 / Madde 05");
  Serial.println("Durum kodlari: 0 BEKLEMEDE, 1 HAREKET, 2 ENGEL_DURDU, 6 KACIS_MANEVRASI, 7 ARIZA");
  Serial.println("Telemetri: TLM ile baslayan satirlar Madde 04 paketidir (27 bayt, onaltilik), 500 ms'de bir");
  lastRampMs = millis();
  enterState(State::Init, millis(), "sensor isiniyor");
}

void loop() {
  const uint32_t now = millis();
  updateSensor(now);
  updateStateMachine(now);
  updateRamp(now);
  if (now - lastTelemetry >= TELEMETRY_PERIOD_MS) {
    lastTelemetry = now;
    sendTelemetry(now);
  }
}
