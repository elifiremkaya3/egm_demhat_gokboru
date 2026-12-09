#!/bin/sh
# sketch.ino masaüstü testini iki ölçüm moduyla derleyip çalıştırır.
#   USE_ECHO_INTERRUPT=1 : ESP32 (ECHO kesmeyle ölçülür)
#   USE_ECHO_INTERRUPT=0 : Uno / Tinkercad (ECHO pulseIn ile ölçülür)
set -e
cd "$(dirname "$0")"
OUT="${TMPDIR:-/tmp}"
for mode in 1 0; do
  g++ -std=gnu++11 -Wall -Wextra -Wpedantic -Wshadow -Wconversion -Wno-sign-conversion -Werror \
      -DUSE_ECHO_INTERRUPT=$mode -I. test_sketch.cpp -o "$OUT/test_sketch_$mode"
  "$OUT/test_sketch_$mode"
  echo
done
