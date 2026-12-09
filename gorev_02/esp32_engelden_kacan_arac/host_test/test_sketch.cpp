// sketch.ino durum makinesinin masaüstü testi.
// İki ölçüm modu da test edilir (run_tests.sh):
//   -DUSE_ECHO_INTERRUPT=1  ESP32 davranışı: ECHO kesmeyle ölçülür
//   -DUSE_ECHO_INTERRUPT=0  Uno davranışı: ECHO pulseIn ile ölçülür
#include "Arduino.h"

#include "../sketch.ino"

#include <cstdlib>
#include <cstring>

// ---- mock tanımları
namespace mock {
uint64_t now_us = 0;
int pin_mode[64] = {0};
int pin_level[64] = {0};
int pin_pwm[64] = {0};
unsigned long pulse_calls = 0;
unsigned long (*echo_us)() = nullptr;
void (*isr)() = nullptr;
std::vector<std::string> serial_lines;
}  // namespace mock
MockSerial Serial;

// ---- senaryo değişkenleri
static unsigned g_dist_cm = 100;
static bool g_connected = true;
static unsigned long g_raw_us = 0;  // != 0 ise mesafe yerine bu darbe süresi
static unsigned long echo() {
  if (!g_connected) return 0;
  if (g_raw_us) return g_raw_us;
  return g_dist_cm * 58UL;
}

// ---- HC-SR04 taklidi: tetik bitince yankı darbesini zamanlar (kesme modunda)
struct EchoEvent {
  uint64_t t;
  int level;
};
static std::vector<EchoEvent> events;
static unsigned long trig_count = 0;

static void schedule(uint64_t t, int level) {
  std::vector<EchoEvent>::iterator it = events.begin();
  while (it != events.end() && it->t <= t) ++it;
  events.insert(it, EchoEvent{t, level});
}

void mock::on_digital_write(uint8_t pin, int old_level, int new_level) {
  if (pin != PIN_TRIG || old_level != HIGH || new_level != LOW) return;
  trig_count++;
  if (!mock::isr) return;  // pulseIn modunda yankı doğrudan pulseIn'den okunur
  const unsigned long width = echo();
  if (width == 0) return;  // yankı yok
  const uint64_t rise = mock::now_us + 500;  // 8 x 40 kHz patlama + gecikme
  schedule(rise, HIGH);
  schedule(rise + width, LOW);
}

static int failures = 0;
static int checks = 0;
#define CHECK(cond, msg)                                              \
  do {                                                                \
    checks++;                                                         \
    if (cond) {                                                       \
      std::printf("  [OK]   %s\n", msg);                              \
    } else {                                                          \
      std::printf("  [HATA] %s  (satir %d)\n", msg, __LINE__);        \
      failures++;                                                     \
    }                                                                 \
  } while (0)

// 1 ms ilerle: arada düşen yankı kenarlarında kesmeyi çağır, sonra loop()'u çalıştır.
static void tick(unsigned long ms) {
  for (unsigned long i = 0; i < ms; i++) {
    const uint64_t target = mock::now_us + 1000;
    while (!events.empty() && events.front().t <= target) {
      const EchoEvent e = events.front();
      events.erase(events.begin());
      mock::now_us = e.t;
      mock::pin_level[PIN_ECHO] = e.level;
      if (mock::isr) mock::isr();
    }
    mock::now_us = target;
    loop();
  }
}

// Durum değişene kadar (en çok max_ms) ilerle; geçen süreyi döndür.
static long until_change(unsigned long max_ms) {
  State s0 = state;
  for (unsigned long i = 1; i <= max_ms; i++) {
    tick(1);
    if (state != s0) return (long)i;
  }
  return -1;
}

static bool L(uint8_t pin) { return mock::pin_level[pin] == HIGH; }
static bool dirs(bool in1, bool in2, bool in3, bool in4) {
  return L(PIN_IN1) == in1 && L(PIN_IN2) == in2 && L(PIN_IN3) == in3 && L(PIN_IN4) == in4;
}
static bool pwm(int ena, int enb) { return mock::pin_pwm[PIN_ENA] == ena && mock::pin_pwm[PIN_ENB] == enb; }
static bool forward_full() { return dirs(1, 0, 1, 0) && pwm(PWM_CRUISE, PWM_CRUISE); }
static bool braking() { return dirs(0, 0, 0, 0) && pwm(255, 255); }
static bool reversing_full() { return dirs(0, 1, 0, 1) && pwm(PWM_REVERSE, PWM_REVERSE); }
static bool turning_full() { return dirs(1, 0, 0, 1) && pwm(PWM_TURN, PWM_TURN); }

// TLM satırını 27 bayta çevirir. Biçim hatalıysa false.
static bool parse_tlm(const std::string& line, uint8_t* out) {
  if (line.size() != 3 + 3 * 27 || line.compare(0, 3, "TLM") != 0) return false;
  for (int i = 0; i < 27; i++) {
    unsigned v = 0;
    if (line[3 + 3 * i] != ' ' || std::sscanf(line.c_str() + 4 + 3 * i, "%2x", &v) != 1) return false;
    out[i] = (uint8_t)v;
  }
  return true;
}

static uint16_t rd16(const uint8_t* p) { return (uint16_t)(p[0] | (p[1] << 8)); }
static uint32_t rd32(const uint8_t* p) {
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

// Python çapraz testi için: kısa bir senaryo çalıştırıp bütün TLM satırlarını basar.
static int dump_tlm() {
  mock::echo_us = echo;
  setup();
  tick(1200);       // ileri
  g_dist_cm = 20;   // engel: dur -> geri -> dön
  tick(1300);
  g_dist_cm = 120;  // yol açıldı
  tick(1000);
  for (const std::string& s : mock::serial_lines)
    if (s.compare(0, 4, "TLM ") == 0) std::printf("%s\n", s.c_str());
  return 0;
}

int main(int argc, char** argv) {
  if (argc > 1 && std::strcmp(argv[1], "--dump-tlm") == 0) return dump_tlm();
  mock::echo_us = echo;
  char msg[160];
  const bool irq = USE_ECHO_INTERRUPT;
  std::printf("=== Olcum modu: %s ===\n", irq ? "KESME (ESP32)" : "pulseIn (Uno)");

  std::puts("1) Acilis ve yumusak kalkis");
  setup();
  CHECK(state == State::Init && braking(), "acilista BASLANGIC durumu, motorlar frende");
  CHECK((mock::isr != nullptr) == irq, irq ? "ECHO kesmesi baglandi" : "pulseIn modunda kesme baglanmadi");
  long dt = until_change(1000);
  std::snprintf(msg, sizeof msg, "3 gecerli olcumden sonra ILERI (%ld ms)", dt);
  CHECK(state == State::Forward && dt >= 180 && dt <= 190, msg);
  CHECK(dirs(1, 0, 1, 0) && mock::pin_pwm[PIN_ENA] <= RAMP_STEP_PER_MS,
        "kalkis aninda yon ileri, PWM sifirdan basliyor (ani akim yok)");
  tick(49);
  CHECK(mock::pin_pwm[PIN_ENA] == 100, "50 ms'de PWM 100 (2 adim/ms)");
  tick(51);
  CHECK(forward_full(), "100 ms'de tam hiz (PWM 200)");

  std::puts("2) Tek hatali olcum (medyan filtresi)");
  g_dist_cm = 10;
  tick(60);  // tam bir olcum
  g_dist_cm = 100;
  tick(400);
  CHECK(state == State::Forward, "tek 10 cm okumasi araci durdurmadi");

  std::puts("3) Engel algilama -> DUR -> GERI -> DON");
  g_dist_cm = 20;
  dt = until_change(1000);
  CHECK(state == State::Stop && braking(), "engel < 25 cm: DUR, fren ayni milisaniyede");
  std::snprintf(msg, sizeof msg, "tepki suresi %ld ms <= 125 ms (2 olcum)", dt);
  CHECK(dt > 0 && dt <= 125, msg);
  dt = until_change(1000);
  CHECK(state == State::Reverse && dirs(0, 1, 0, 1) && dt == (long)STOP_MS, "300 ms fren sonra GERI");
  const uint32_t rev_start = millis();
  tick(100);
  CHECK(reversing_full(), "geri hizina yumusak ulasildi (PWM 160)");
  until_change(1000);
  CHECK(state == State::Turn && millis() - rev_start == REVERSE_MS, "400 ms geri sonra DON");
  CHECK(speedL == -PWM_REVERSE + RAMP_STEP_PER_MS, "sol motor -160'tan +170'e sicramadi, rampa ile donuyor");
  tick(200);
  CHECK(turning_full(), "yerinde saga donus tam hizda (sol ileri, sag geri)");

  std::puts("4) Histerezis");
  g_dist_cm = 30;  // 25 < 30 < 40
  tick(1000);
  CHECK(state == State::Turn, "30 cm (esikler arasi) donusten cikarmadi");

  std::puts("5) Sikisma ve donusten cikis");
  until_change(3000);
  CHECK(state == State::Stop, "MAX_TURN_MS (3 s) dolunca tekrar DUR");
  until_change(1000);  // -> Reverse
  until_change(1000);  // -> Turn
  CHECK(state == State::Turn, "ikinci manevrada tekrar DON");
  g_dist_cm = 120;  // yol hemen acildi
  dt = until_change(2000);
  CHECK(state == State::Forward && dirs(1, 0, 0, 1), "yol >= 40 cm: ILERI hedeflendi, sag motor henuz yon degistirmedi");
  std::snprintf(msg, sizeof msg, "donusten cikis %ld ms >= 350 ms (MIN_TURN_MS)", dt);
  CHECK(dt >= (long)MIN_TURN_MS, msg);
  CHECK(speedR >= -PWM_TURN && speedR <= -PWM_TURN + RAMP_STEP_PER_MS, "sag motor -170'ten +200'e sicramadi");
  tick(200);
  CHECK(forward_full(), "200 ms icinde iki motor tam hiz ileri");

  std::puts("6) Menzil disi yanki (~38 ms darbe) = yol acik");
  g_raw_us = 38000;
  tick(500);
  CHECK(state == State::Forward && distanceCm == MAX_RANGE_CM, "38 ms darbe 400 cm okundu, ariza sayilmadi");
  g_raw_us = 0;

  std::puts("7) Sensor kopmasi -> ARIZA -> geri donus");
  g_connected = false;
  dt = until_change(1000);
  CHECK(state == State::Fault && braking(), "yanki gelmeyince ARIZA, motorlar frende");
  const long lo = irq ? 300 : 240, hi = irq ? 361 : 301;
  std::snprintf(msg, sizeof msg, "arizaya gecis %ld ms (5 yankisiz olcum)", dt);
  CHECK(dt > lo && dt <= hi, msg);
  tick(2000);
  CHECK(state == State::Fault && braking(), "kopukken ARIZA durumunda kalir (kor surus yok)");
  g_connected = true;
  g_dist_cm = 100;
  dt = until_change(1000);
  std::snprintf(msg, sizeof msg, "sensor geri gelince 3 taze olcumle ILERI (%ld ms)", dt);
  CHECK(state == State::Forward && dt >= 120 && dt <= 190, msg);

  std::puts("8) 40 ms'den uzun darbe gecersiz");
  g_raw_us = 45000;
  until_change(1000);
  CHECK(state == State::Fault, "45 ms darbe gecerli olcum sayilmadi -> ARIZA");
  g_raw_us = 0;
  until_change(1000);
  CHECK(state == State::Forward, "normal yankiyla tekrar ILERI");

  std::puts("9) Olcum periyodu, bloklamama ve seri port");
  const unsigned long trig0 = trig_count;
  tick(6000);
  std::snprintf(msg, sizeof msg, "6 s'de %lu olcum (beklenen 100, periyot 60 ms)", trig_count - trig0);
  CHECK(trig_count - trig0 == 100, msg);
  if (irq) {
    CHECK(mock::pulse_calls == 0, "kesme modunda pulseIn hic cagrilmadi: dongu yankiyi beklemiyor");
  } else {
    CHECK(mock::pulse_calls > 0, "pulseIn modunda olcum pulseIn ile yapiliyor");
  }
  bool saw_stop = false, saw_fault = false;
  for (const std::string& s : mock::serial_lines) {
    if (s.find("DURUM=2 DUR") != std::string::npos) saw_stop = true;
    if (s.find("DURUM=7 ARIZA") != std::string::npos) saw_fault = true;
  }
  CHECK(saw_stop && saw_fault, "seri portta durum kodlari (2, 7) raporlandi");
  std::printf("\n  Ornek seri port satirlari:\n");
  int shown = 0;
  for (const std::string& s : mock::serial_lines) {
    if (s.find("ENGEL ALGILANDI") != std::string::npos || s.find("geri geliyor") != std::string::npos ||
        s.find("donuyor") != std::string::npos || s.find("yol acildi") != std::string::npos) {
      std::printf("    %s\n", s.c_str());
      if (++shown == 4) break;
    }
  }

  std::puts("10) Telemetri paketi (Madde 04 bicimi)");
  const uint8_t check[] = {'1', '2', '3', '4', '5', '6', '7', '8', '9'};
  CHECK(crc16Ccitt(check, 9) == 0x29B1, "CRC-16/CCITT-FALSE kontrol degeri 0x29B1");
  std::vector<std::string> tlm;
  for (const std::string& s : mock::serial_lines)
    if (s.compare(0, 4, "TLM ") == 0) tlm.push_back(s);
  std::snprintf(msg, sizeof msg, "%zu TLM satiri uretildi", tlm.size());
  CHECK(tlm.size() > 20, msg);
  bool all_ok = true, seq_ok = true, time_ok = true;
  uint8_t prev[27] = {0}, pkt[27];
  for (size_t i = 0; i < tlm.size(); i++) {
    if (!parse_tlm(tlm[i], pkt)) { all_ok = false; break; }
    const bool frame_ok = pkt[0] == 0xAA && pkt[1] == 0x55 && pkt[2] == 1 && pkt[3] == 0x01 &&
                          pkt[4] == VEHICLE_ID && pkt[23] == 255 && rd16(pkt + 25) == crc16Ccitt(pkt + 2, 23);
    if (!frame_ok) all_ok = false;
    if (i > 0) {
      if (rd16(pkt + 5) != (uint16_t)(rd16(prev + 5) + 1)) seq_ok = false;
      if (rd32(pkt + 7) - rd32(prev + 7) != TELEMETRY_PERIOD_MS) time_ok = false;
    }
    std::memcpy(prev, pkt, 27);
  }
  CHECK(all_ok, "her paket 27 bayt: senkron, surum, arac kimligi 2, batarya 255, CRC dogru");
  CHECK(seq_ok && time_ok, "sira no 1'er artiyor, zaman damgasi 500 ms araliklarla");
  // ILERI durumunda hiz alani: 200/255 x 50 cm/s = 39 cm/s
  g_dist_cm = 100;
  until_change(1000);
  tick(600);
  const std::string last = mock::serial_lines.back();
  CHECK(parse_tlm(last, pkt) && pkt[24] == 1 && rd16(pkt + 21) == 39,
        "ILERI'de durum kodu 1 ve hiz 39 cm/s (PWM 200, V_MAX 0,5 m/s)");

  std::printf("\n%s: %d kontrol, %d hata\n", failures ? "BASARISIZ" : "TUM TESTLER GECTI", checks, failures);
  return failures ? EXIT_FAILURE : EXIT_SUCCESS;
}
