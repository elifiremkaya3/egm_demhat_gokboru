// Masaüstü test için asgari Arduino API taklidi (sadece sketch'in kullandıkları).
// Zaman mikro saniye çözünürlüklüdür; pin durumları, HC-SR04 yankısı ve ECHO kesmesi
// test kodundan yönetilir.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

#define HIGH 1
#define LOW 0
#define INPUT 0
#define OUTPUT 1
#define CHANGE 3

namespace mock {
extern uint64_t now_us;
extern int pin_mode[64];
extern int pin_level[64];
extern int pin_pwm[64];
extern unsigned long pulse_calls;
extern unsigned long (*echo_us)();  // bir sonraki yankı darbesinin süresi (µs), 0 = yankı yok
extern void (*isr)();               // attachInterrupt ile bağlanan ECHO kesmesi
extern std::vector<std::string> serial_lines;
void on_digital_write(uint8_t pin, int old_level, int new_level);  // test kodunda tanımlı
}  // namespace mock

// Hedef kartlarda unsigned long 32 bittir; masaüstünde aynı genişlik için uint32_t.
inline uint32_t millis() { return static_cast<uint32_t>(mock::now_us / 1000); }
inline uint32_t micros() { return static_cast<uint32_t>(mock::now_us); }
inline void delayMicroseconds(unsigned int) {}
inline void pinMode(uint8_t p, uint8_t m) { mock::pin_mode[p] = m; }
inline int digitalRead(uint8_t p) { return mock::pin_level[p]; }
inline void digitalWrite(uint8_t p, uint8_t v) {
  const int old = mock::pin_level[p];
  mock::pin_level[p] = v;
  mock::on_digital_write(p, old, v);
}
inline void analogWrite(uint8_t p, int v) { mock::pin_pwm[p] = v; }
inline unsigned long pulseIn(uint8_t, uint8_t, unsigned long timeout) {
  mock::pulse_calls++;
  unsigned long us = mock::echo_us();
  return us > timeout ? 0 : us;  // gerçek pulseIn: zaman aşımında 0 döner
}
inline int digitalPinToInterrupt(uint8_t p) { return p; }
inline void attachInterrupt(int, void (*fn)(), int) { mock::isr = fn; }

struct MockSerial {
  void begin(unsigned long) {}
  void println(const char* s) { mock::serial_lines.push_back(s); }
};
extern MockSerial Serial;
