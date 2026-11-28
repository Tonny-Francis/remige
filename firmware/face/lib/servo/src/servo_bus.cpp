#include "servo_bus.h"

namespace servo {

namespace {

constexpr float steps_per_deg(Kind k) { return k == Kind::STS ? 4096.0f / 360.0f : 1024.0f / 300.0f; }
constexpr int16_t max_steps(Kind k) { return k == Kind::STS ? 4095 : 1023; }

void put16(uint8_t* p, Kind k, uint16_t v) {
  if (k == Kind::STS) {
    p[0] = v & 0xFF, p[1] = v >> 8;
  } else {
    p[0] = v >> 8, p[1] = v & 0xFF;
  }
}

// Fecha o pacote: cabeçalho, LEN e checksum. `body` = INSTR + params já em out[4..].
size_t finish(uint8_t* out, uint8_t id, size_t nparams) {
  out[0] = out[1] = 0xFF;
  out[2] = id;
  out[3] = (uint8_t)(nparams + 2);
  uint8_t sum = id + out[3];
  for (size_t i = 0; i < nparams + 1; ++i) sum += out[4 + i];
  out[5 + nparams] = (uint8_t)~sum;
  return 6 + nparams;
}

}  // namespace

int16_t to_steps(const Joint& j, float deg) {
  if (deg < j.min_deg) deg = j.min_deg;
  if (deg > j.max_deg) deg = j.max_deg;
  float s = j.center + j.dir * deg * steps_per_deg(j.kind);
  int v = (int)(s + (s >= 0 ? 0.5f : -0.5f));
  if (v < 0) v = 0;
  if (v > max_steps(j.kind)) v = max_steps(j.kind);
  return (int16_t)v;
}

size_t write_goal(uint8_t* out, size_t cap, const Joint& j, float deg, uint16_t speed) {
  if (cap < 13) return 0;
  out[4] = kWrite;
  out[5] = kAddrGoal;
  put16(out + 6, j.kind, (uint16_t)to_steps(j, deg));
  put16(out + 8, j.kind, 0);
  put16(out + 10, j.kind, speed);
  return finish(out, j.id, 7);
}

size_t sync_goal(uint8_t* out, size_t cap, const Joint* joints, const float* deg, size_t n,
                 uint16_t speed) {
  const size_t per = 7;  // id + posição + tempo + velocidade
  const size_t nparams = 2 + n * per;
  if (n == 0 || cap < nparams + 6) return 0;
  out[4] = kSyncWrite;
  out[5] = kAddrGoal;
  out[6] = 6;  // bytes de dado por servo
  uint8_t* p = out + 7;
  for (size_t i = 0; i < n; ++i) {
    const Joint& j = joints[i];
    p[0] = j.id;
    put16(p + 1, j.kind, (uint16_t)to_steps(j, deg[i]));
    put16(p + 3, j.kind, 0);
    put16(p + 5, j.kind, speed);
    p += per;
  }
  return finish(out, kBroadcast, nparams);
}

size_t write_torque(uint8_t* out, size_t cap, uint8_t id, bool on) {
  if (cap < 8) return 0;
  out[4] = kWrite;
  out[5] = kAddrTorque;
  out[6] = on ? 1 : 0;
  return finish(out, id, 2);
}

}  // namespace servo
