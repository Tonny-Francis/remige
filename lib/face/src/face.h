// Rosto da Valentina: estado + volume da fala -> olhos e boca.
//
// Não conhece tela, rede nem relógio. Quem chama passa o tempo (ms), as
// mensagens MQTT e uma tela/sprite do LovyanGFX para desenhar. Assim o mesmo
// código roda no ESP32 e no simulador do Mac.
#pragma once

#include <stddef.h>
#include <stdint.h>

#ifndef LGFX_USE_V1
#define LGFX_USE_V1
#endif
#include <LovyanGFX.hpp>

namespace face {

enum class State : uint8_t { Idle, Awake, Listening, Thinking, Speaking, Error, Offline };

// `{"state": "speaking"}` -> State. Desconhecido vira Idle (o protocolo pode crescer).
State parse_state(const char* payload, size_t len);
const char* state_name(State s);

class Face {
 public:
  void begin(uint32_t now_ms, uint32_t seed = 1);

  // Mensagens do broker; podem chegar a qualquer momento entre frames.
  void on_state(State s, uint32_t now_ms);
  void on_level(uint8_t level, uint32_t now_ms);  // 0..255, valentina/face/level
  // Sem broker ou sem Wi-Fi: o rosto dorme até a conexão voltar.
  void on_link(bool up, uint32_t now_ms);

  // Avança a animação e desenha um frame inteiro (240x240) em `gfx`.
  void render(lgfx::LovyanGFX& gfx, uint32_t now_ms);

  State state() const { return state_; }
  State shown_state() const;  // o que está na tela (Offline se o link caiu)

 private:
  float rnd();  // [0, 1), determinístico pela semente
  void update(uint32_t now_ms, float dt);

  State state_ = State::Offline;
  bool link_up_ = false;
  uint32_t state_since_ = 0;
  uint32_t last_ms_ = 0;
  uint32_t rng_ = 1;

  // voz
  float level_target_ = 0, level_ = 0;
  uint32_t level_at_ = 0;

  // olhos (valores suavizados -> alvo de cada estado)
  float open_ = 0, open_target_ = 0;      // abertura 0..1
  float gaze_x_ = 0, gaze_y_ = 0;         // -1..1
  float look_x_ = 0, look_y_ = 0;         // alvo do olhar à toa
  uint32_t next_look_ = 0;
  uint32_t blink_at_ = 0;                 // início do próximo piscar
  float hue_r_ = 0, hue_g_ = 0, hue_b_ = 0;
};

}  // namespace face
