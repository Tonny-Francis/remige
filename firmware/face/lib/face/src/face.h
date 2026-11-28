// Rosto da Valentina: estado + humor + volume da fala -> olhos e boca.
//
// Não conhece tela, rede nem relógio. Quem chama passa o tempo (ms), as
// mensagens MQTT e uma tela/sprite do LovyanGFX para desenhar. Assim o mesmo
// código roda no ESP32 e no simulador do Mac.
//
// O desenho é procedural, como nos robôs da Anki: cada olho é um retângulo
// arredondado recortado por uma pálpebra de cima (altura e inclinação) e uma
// de baixo (curva, para o olho sorrindo). Cada humor é só um conjunto desses
// números, e a troca de humor interpola os números em vez de trocar imagens.
#pragma once

#include <stddef.h>
#include <stdint.h>

#ifndef LGFX_USE_V1
#define LGFX_USE_V1
#endif
#include <LovyanGFX.hpp>

namespace face {

// O que ela está fazendo (valentina/face/state).
enum class State : uint8_t { Idle, Awake, Listening, Thinking, Speaking, Error, Offline };

// Como ela está (valentina/face/mood). Independe do estado: "falando feliz".
enum class Mood : uint8_t {
  Neutral, Happy, Sad, Surprised, Angry, Curious, Proud, Worried, Sleepy, Count
};

// `{"state": "speaking"}` -> State. Desconhecido vira Idle (o protocolo pode crescer).
State parse_state(const char* payload, size_t len);
const char* state_name(State s);

// `{"mood": "happy", "intensity": 0.7}` -> humor e intensidade em [0, 1].
// Humor desconhecido vira Neutral; sem intensidade, 1.
void parse_mood(const char* payload, size_t len, Mood* mood, float* intensity);
const char* mood_name(Mood m);

// Gesto de cabeça pedido pela Valentina (valentina/face/gesture): acenar que sim,
// balançar que não, inclinar de lado. Dura ~1,2 s e se soma à pose do momento.
enum class Gesture : uint8_t { None, Nod, Shake, Tilt };

// `{"gesture": "nod"}` -> Gesture. Desconhecido vira None.
Gesture parse_gesture(const char* payload, size_t len);
const char* gesture_name(Gesture g);

// `{"yaw": 20, "pitch": -5, "seconds": 3}` -> para onde olhar (graus) e por quanto tempo.
// yaw + = para a direita dela; pitch + = para cima. Sem `seconds`, 3 s.
bool parse_look(const char* payload, size_t len, float* yaw, float* pitch, float* seconds);

// Pose da cabeça em graus, para os servos. 0 = parada olhando em frente.
//   neck: base do pescoço (+ inclina para a frente)    pitch: acenar (+ olha para cima)
//   yaw: girar (+ para a direita dela)                   roll: inclinar (+ orelha direita desce)
//   ant_l, ant_r: antenas (+ para trás/em pé, - caídas para a frente)
struct Pose {
  float neck, pitch, yaw, roll, ant_l, ant_r;
};

// Parâmetros de um olhar. Todos interpoláveis.
struct Look {
  float lid_top;     // fração do olho coberta pela pálpebra de cima (0..1)
  float lid_tilt;    // + = canto de dentro mais baixo (bravo); - = de fora (triste)
  float lid_bottom;  // fração coberta de baixo, em curva (olho sorrindo)
  float scale_l, scale_r;  // tamanho de cada olho
  float dy_l, dy_r;        // deslocamento vertical de cada olho (px)
  float smile;       // boca em repouso: + sorriso, - tristeza
  float mouth_open;  // boca em "o" (surpresa)
  float tint_r, tint_g, tint_b, tint_k;  // cor puxada para tint, com peso tint_k
};

const Look& look_of(Mood m);

class Face {
 public:
  void begin(uint32_t now_ms, uint32_t seed = 1);

  // Mensagens do broker; podem chegar a qualquer momento entre frames.
  void on_state(State s, uint32_t now_ms);
  void on_mood(Mood m, float intensity, uint32_t now_ms);
  void on_level(uint8_t level, uint32_t now_ms);  // 0..255, valentina/face/level
  // Sem broker ou sem Wi-Fi: o rosto dorme até a conexão voltar.
  void on_link(bool up, uint32_t now_ms);

  void on_gesture(Gesture g, uint32_t now_ms);
  // Olhar para (yaw, pitch) graus por `seconds`; depois volta ao olhar do estado.
  void on_look(float yaw, float pitch, float seconds, uint32_t now_ms);

  // Modo de uma tela: avança a animação e desenha os dois olhos e a boca (240x240).
  void render(lgfx::LovyanGFX& gfx, uint32_t now_ms);

  // Modo do robô (uma tela redonda por olho): `tick` avança a animação uma vez por
  // frame, depois `render_eye` desenha cada olho grande na sua tela. A boca vira a
  // faixa de luz (level()).
  void tick(uint32_t now_ms);
  void render_eye(lgfx::LovyanGFX& gfx, int side, uint32_t now_ms);  // side -1 = esquerdo

  const Pose& pose() const { return pose_; }
  float level() const { return level_; }

  State state() const { return state_; }
  Mood mood() const { return mood_; }
  State shown_state() const;  // o que está na tela (Offline se o link caiu)

 private:
  float rnd();  // [0, 1), determinístico pela semente
  void update(uint32_t now_ms, float dt);
  void draw_eye(lgfx::LovyanGFX& gfx, int side, int cx, int cy, int w, int h, uint32_t ink,
                int radius);
  void draw_mouth(lgfx::LovyanGFX& gfx, float t, uint32_t ink);
  void update_pose(uint32_t now_ms, float t, float dt);
  float blink_now(uint32_t now_ms) const;

  State state_ = State::Offline;
  Mood mood_ = Mood::Neutral;
  float mood_k_ = 1;
  bool link_up_ = false;
  uint32_t state_since_ = 0;
  uint32_t last_ms_ = 0;
  uint32_t rng_ = 1;

  // voz
  float level_target_ = 0, level_ = 0;
  uint32_t level_at_ = 0;

  // olhos (valores suavizados -> alvo de cada estado e humor)
  Look look_{};
  float open_ = 0;                 // abertura 0..1 (estado)
  float gaze_x_ = 0, gaze_y_ = 0;  // -1..1
  float look_x_ = 0, look_y_ = 0;  // alvo do olhar à toa
  uint32_t next_look_ = 0;
  uint32_t blink_at_ = 0;          // início do próximo piscar
  float hue_r_ = 0, hue_g_ = 0, hue_b_ = 0;

  // cabeça
  Pose pose_{};
  Gesture gesture_ = Gesture::None;
  uint32_t gesture_at_ = 0;
  float look_yaw_ = 0, look_pitch_ = 0;
  uint32_t look_until_ = 0;
};

}  // namespace face
