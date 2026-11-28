// Barramento serial dos servos Feetech (meio-duplex, 1 Mbps).
//
// Só monta os pacotes: quem chama manda os bytes pela UART (ESP32) ou confere
// num teste (Mac). Dois sabores do mesmo protocolo:
//   STS (STS3215): posição de 12 bits (4096 por volta), números em little-endian;
//   SCS (SCS0009): posição de 10 bits (1024 em ~300°), números em big-endian.
// Pacote: FF FF ID LEN INSTR PARAMS... CHK, com LEN = nº de params + 2 e
// CHK = ~(ID + LEN + INSTR + soma dos params).
#pragma once

#include <stddef.h>
#include <stdint.h>

namespace servo {

enum class Kind : uint8_t { STS, SCS };

constexpr uint8_t kBroadcast = 0xFE;
constexpr uint8_t kWrite = 0x03, kSyncWrite = 0x83;
constexpr uint8_t kAddrTorque = 0x28, kAddrGoal = 0x2A;  // torque ligado; posição, tempo, velocidade

// Uma junta: id no barramento, sabor, centro em passos, sentido e limites em graus.
struct Joint {
  const char* name;
  uint8_t id;
  Kind kind;
  int16_t center;  // passos com a junta em 0°
  int8_t dir;      // +1 ou -1, conforme o servo foi montado
  float min_deg, max_deg;
};

// Graus -> passos do servo, com o limite da junta.
int16_t to_steps(const Joint& j, float deg);

// WRITE de posição numa junta (tempo 0 e velocidade `speed`, 0 = máxima).
size_t write_goal(uint8_t* out, size_t cap, const Joint& j, float deg, uint16_t speed);

// SYNC WRITE de posição em várias juntas do mesmo sabor, num pacote só.
size_t sync_goal(uint8_t* out, size_t cap, const Joint* joints, const float* deg, size_t n,
                 uint16_t speed);

// Liga (1) ou desliga (0) o torque de uma junta.
size_t write_torque(uint8_t* out, size_t cap, uint8_t id, bool on);

}  // namespace servo
