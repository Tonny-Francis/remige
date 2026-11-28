// Teste no Mac, sem PlatformIO:
//   c++ -std=c++17 -Ilib/servo/src lib/servo/src/servo_bus.cpp tests_host/servo_test.cpp -o /tmp/servo_test && /tmp/servo_test
#include <cassert>
#include <cstdio>
#include "servo_bus.h"
#include "head_joints.h"
using namespace servo;
int main() {
  uint8_t b[64];
  // Exemplo do manual Feetech (STS): servo 1 para a posição 2048, tempo 0, velocidade 1000
  Joint j{"t", 1, Kind::STS, 2048, 1, -180, 180};
  size_t n = write_goal(b, sizeof b, j, 0, 1000);
  const uint8_t want[] = {0xFF, 0xFF, 0x01, 0x09, 0x03, 0x2A, 0x00, 0x08, 0x00, 0x00, 0xE8, 0x03, 0xD5};
  assert(n == sizeof want);
  for (size_t i = 0; i < n; ++i) assert(b[i] == want[i]);
  // SCS é big-endian: 511 -> 0x01 0xFF
  n = write_goal(b, sizeof b, kRoll, 0, 0);
  assert(b[6] == 0x01 && b[7] == 0xFF);
  // limites e sentido
  assert(to_steps(kNeck, 90) == to_steps(kNeck, 35));
  assert(to_steps(kAntR, 10) < 511 && to_steps(kAntL, 10) > 511);
  // sync de 3 servos: 2 + 3*7 params
  float deg[3] = {0, 10, -10};
  n = sync_goal(b, sizeof b, kSts, deg, 3, 0);
  assert(n == 6 + 2 + 21 && b[2] == 0xFE && b[4] == 0x83 && b[6] == 6 && b[7] == 1);
  uint8_t sum = 0;
  for (size_t i = 2; i < n - 1; ++i) sum += b[i];
  assert((uint8_t)~sum == b[n - 1]);
  n = write_torque(b, sizeof b, 3, true);
  assert(n == 8 && b[5] == 0x28 && b[6] == 1);
  std::puts("servo_bus ok");
}
