// Simulador do rosto no Mac: o mesmo lib/face do ESP32, numa janela SDL.
//
//   .pio/build/native/program                 janela, ouvindo o MQTT
//   .pio/build/native/program --render out    grava uma folha com todos os
//                                             estados em out/estados.bmp e sai
//
// Broker: FACE_MQTT_HOST (padrão localhost), FACE_MQTT_PORT (1883),
// FACE_TOPIC (valentina/face). Sem broker, o rosto dorme e tenta de novo.
// FACE_SIM_SCALE (1 a 4, padrão 2) amplia a janela.
#ifndef LGFX_USE_V1
#define LGFX_USE_V1
#endif
#include <LovyanGFX.hpp>
#include <LGFX_AUTODETECT.hpp>
#include <mosquitto.h>

#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <mutex>
#include <string>
#include <thread>

#include "face.h"

namespace {

uint32_t now_ms() {
  using namespace std::chrono;
  static const auto t0 = steady_clock::now();
  return (uint32_t)duration_cast<milliseconds>(steady_clock::now() - t0).count();
}

const char* env_or(const char* name, const char* fallback) {
  const char* v = std::getenv(name);
  return v && *v ? v : fallback;
}

// Cantos fora do círculo em cinza: a tela real é redonda.
void mask_round(lgfx::LovyanGFX& gfx, int x0 = 0, int y0 = 0) {
  gfx.fillArc(x0 + 120, y0 + 120, 175, 120, 0, 360, lgfx::color888(40, 40, 46));
}

// Modo do robô: as duas telas lado a lado e, embaixo, a cabeça vista de frente com a
// pose que vai para os servos (pescoço, acenar, girar, inclinar e antenas).
constexpr int kCanvasW = 480, kCanvasH = 420;

void draw_pose(lgfx::LovyanGFX& g, const face::Pose& p, int x0, int y0) {
  const uint32_t bg = lgfx::color888(24, 24, 28), ink = lgfx::color888(225, 160, 110);
  const uint32_t dim = lgfx::color888(110, 110, 120);
  g.fillRect(x0, y0, kCanvasW, kCanvasH - y0, bg);
  // cabeça de frente: girar desloca, acenar sobe/desce, inclinar gira o retângulo
  const float cx = x0 + 150 + p.yaw * 2.2f, cy = y0 + 92 - p.pitch * 1.6f + p.neck * 1.2f;
  const float a = p.roll * 3.14159f / 180.0f, ca = cosf(a), sa = sinf(a);
  auto rot = [&](float x, float y, int* ox, int* oy) {
    *ox = (int)(cx + x * ca - y * sa);
    *oy = (int)(cy + x * sa + y * ca);
  };
  const float hw = 62, hh = 44;
  int px[4], py[4];
  const float corners[4][2] = {{-hw, -hh}, {hw, -hh}, {hw, hh}, {-hw, hh}};
  for (int i = 0; i < 4; ++i) rot(corners[i][0], corners[i][1], &px[i], &py[i]);
  g.drawLine(x0 + 150, y0 + 170, (int)cx, (int)(cy + hh), dim);  // pescoço
  g.fillTriangle(px[0], py[0], px[1], py[1], px[2], py[2], ink);
  g.fillTriangle(px[0], py[0], px[2], py[2], px[3], py[3], ink);
  for (int side = -1; side <= 1; side += 2) {  // olhos e antenas
    int ex, ey;
    rot(side * 26.0f, -2.0f, &ex, &ey);
    g.fillCircle(ex, ey, 15, lgfx::color888(20, 20, 24));
    // + = em pé (quase vertical); - = caída para fora. 0° fica levemente aberta.
    const float ang = (side < 0 ? p.ant_l : p.ant_r);
    float out = 20.0f - ang * 0.9f;
    out = out < 0 ? 0 : (out > 100 ? 100 : out);
    const float o = out * 3.14159f / 180.0f;
    int bx, by, tx, ty;
    rot(side * 20.0f, -hh, &bx, &by);
    rot(side * (20.0f + 34.0f * sinf(o)), -hh - 34.0f * cosf(o), &tx, &ty);
    g.drawLine(bx, by, tx, ty, ink);
    g.fillCircle(tx, ty, 4, ink);
  }
  g.setTextColor(lgfx::color888(200, 200, 210));
  g.setFont(&fonts::Font2);
  char buf[64];
  const char* names[] = {"pescoco", "acenar", "girar", "inclinar", "antena E", "antena D"};
  const float vals[] = {p.neck, p.pitch, p.yaw, p.roll, p.ant_l, p.ant_r};
  for (int i = 0; i < 6; ++i) {
    std::snprintf(buf, sizeof(buf), "%-9s %+5.0f", names[i], vals[i]);
    g.drawString(buf, x0 + 300, y0 + 22 + i * 22);
  }
}

// Desenha um frame do modo do robô no canvas (a animação já foi avançada com tick).
void compose(lgfx::LGFX_Sprite& canvas, lgfx::LGFX_Sprite& eye, face::Face& f, uint32_t t) {
  for (int side = -1; side <= 1; side += 2) {
    f.render_eye(eye, side, t);
    mask_round(eye);
    eye.pushSprite(&canvas, side < 0 ? 0 : 240, 0);
  }
  draw_pose(canvas, f.pose(), 0, 240);
}

bool write_bmp(const std::string& path, lgfx::LGFX_Sprite& img) {
  const int w = img.width(), h = img.height();
  const int row = (w * 3 + 3) & ~3;
  std::FILE* f = std::fopen(path.c_str(), "wb");
  if (!f) return false;
  uint8_t hdr[54] = {'B', 'M'};
  auto put32 = [&](int off, uint32_t v) { memcpy(hdr + off, &v, 4); };
  put32(2, 54 + row * h);
  put32(10, 54);
  put32(14, 40);
  put32(18, w);
  put32(22, h);
  hdr[26] = 1;
  hdr[28] = 24;
  put32(34, row * h);
  std::fwrite(hdr, 1, 54, f);
  std::string line(row, '\0');
  std::string rgbline(w * 3, '\0');
  for (int y = h - 1; y >= 0; --y) {
    img.readRectRGB(0, y, w, 1, (uint8_t*)rgbline.data());
    for (int x = 0; x < w; ++x) {
      line[x * 3 + 0] = rgbline[x * 3 + 2];
      line[x * 3 + 1] = rgbline[x * 3 + 1];
      line[x * 3 + 2] = rgbline[x * 3 + 0];
    }
    std::fwrite(line.data(), 1, row, f);
  }
  std::fclose(f);
  return true;
}

struct Tile {
  face::State s;
  face::Mood mood;
  uint8_t level;
  uint32_t at_ms;
  const char* label;
};

// Folha com 4 colunas: cada quadro num instante representativo da animação.
int render_tiles(const std::string& path, const Tile* tiles, int count) {
  const int rows = (count + 3) / 4;
  lgfx::LGFX_Sprite sheet;
  sheet.setColorDepth(24);
  if (!sheet.createSprite(4 * 240, rows * 260)) return 2;
  sheet.fillScreen(lgfx::color888(24, 24, 28));
  lgfx::LGFX_Sprite tile(&sheet);
  tile.setColorDepth(16);
  tile.createSprite(240, 240);

  for (int i = 0; i < count; ++i) {
    const Tile& t = tiles[i];
    face::Face f;
    f.begin(0, 7);
    f.on_link(true, 0);
    f.on_state(t.s, 0);
    f.on_mood(t.mood, 1.0f, 0);
    // anda a animação em passos de 33 ms até o instante pedido
    for (uint32_t ms = 0; ms <= t.at_ms; ms += 33) {
      if (t.level) f.on_level(t.level, ms);
      f.render(tile, ms);
    }
    int x = (i % 4) * 240, y = (i / 4) * 260;
    mask_round(tile);
    tile.pushSprite(&sheet, x, y);
    sheet.setTextColor(TFT_WHITE);
    sheet.setFont(&fonts::Font2);
    sheet.drawString(t.label, x + 8, y + 242);
  }
  if (!write_bmp(path, sheet)) {
    std::fprintf(stderr, "não consegui gravar %s\n", path.c_str());
    return 1;
  }
  std::printf("%s\n", path.c_str());
  return 0;
}

// Folha do modo do robô: cada quadro é a cabeça inteira (2 olhos + pose).
int render_robot(const std::string& path) {
  using face::Mood;
  using face::State;
  struct Shot { State s; Mood m; face::Gesture g; uint32_t at; const char* label; };
  const Shot shots[] = {
      {State::Idle, Mood::Neutral, face::Gesture::None, 1500, "parada"},
      {State::Listening, Mood::Neutral, face::Gesture::None, 1500, "ouvindo"},
      {State::Thinking, Mood::Neutral, face::Gesture::None, 1500, "pensando"},
      {State::Idle, Mood::Happy, face::Gesture::None, 1500, "feliz"},
      {State::Idle, Mood::Curious, face::Gesture::None, 1500, "curiosa"},
      {State::Idle, Mood::Sad, face::Gesture::None, 1500, "triste"},
      {State::Idle, Mood::Neutral, face::Gesture::Nod, 330, "acenando que sim"},
      {State::Offline, Mood::Neutral, face::Gesture::None, 1500, "dormindo"},
  };
  const int n = sizeof(shots) / sizeof(shots[0]);
  const int cols = 2, tw = kCanvasW / 2, th = kCanvasH / 2;
  lgfx::LGFX_Sprite sheet;
  sheet.setColorDepth(24);
  if (!sheet.createSprite(cols * tw, ((n + cols - 1) / cols) * (th + 20))) return 2;
  sheet.fillScreen(lgfx::color888(24, 24, 28));
  lgfx::LGFX_Sprite canvas(&sheet), eye(&canvas), small(&sheet);
  canvas.setColorDepth(16);
  canvas.createSprite(kCanvasW, kCanvasH);
  eye.setColorDepth(16);
  eye.createSprite(240, 240);
  for (int i = 0; i < n; ++i) {
    face::Face f;
    f.begin(0, 7);
    f.on_link(shots[i].s != State::Offline, 0);
    f.on_state(shots[i].s, 0);
    f.on_mood(shots[i].m, 1.0f, 0);
    uint32_t g_at = shots[i].g == face::Gesture::None ? 0 : 1000;
    for (uint32_t ms = 0; ms <= shots[i].at + g_at; ms += 33) {
      if (g_at && ms == 990) f.on_gesture(shots[i].g, ms);
      f.tick(ms);
    }
    compose(canvas, eye, f, shots[i].at + g_at);
    const int x = (i % cols) * tw, y = (i / cols) * (th + 20);
    canvas.pushRotateZoom(&sheet, x + tw / 2, y + th / 2, 0, 0.5f, 0.5f);
    sheet.setTextColor(TFT_WHITE);
    sheet.setFont(&fonts::Font2);
    sheet.drawString(shots[i].label, x + 8, y + th + 2);
  }
  if (!write_bmp(path, sheet)) return 1;
  std::printf("%s\n", path.c_str());
  return 0;
}

int render_sheet(const std::string& dir) {
  using face::Mood;
  using face::State;
  const Tile states[] = {
      {State::Idle, Mood::Neutral, 0, 1200, "idle"},
      {State::Awake, Mood::Neutral, 0, 200, "awake"},
      {State::Listening, Mood::Neutral, 0, 900, "listening"},
      {State::Thinking, Mood::Neutral, 0, 700, "thinking"},
      {State::Speaking, Mood::Neutral, 60, 600, "speaking (baixo)"},
      {State::Speaking, Mood::Neutral, 230, 600, "speaking (alto)"},
      {State::Error, Mood::Neutral, 0, 900, "error"},
      {State::Offline, Mood::Neutral, 0, 900, "offline"},
  };
  // Humores em repouso (a boca é do humor) e dois combinados com a fala.
  const Tile moods[] = {
      {State::Idle, Mood::Neutral, 0, 1500, "neutral"},
      {State::Idle, Mood::Happy, 0, 1500, "happy"},
      {State::Idle, Mood::Sad, 0, 1500, "sad"},
      {State::Idle, Mood::Surprised, 0, 1500, "surprised"},
      {State::Idle, Mood::Angry, 0, 1500, "angry"},
      {State::Idle, Mood::Curious, 0, 1500, "curious"},
      {State::Idle, Mood::Proud, 0, 1500, "proud"},
      {State::Idle, Mood::Worried, 0, 1500, "worried"},
      {State::Idle, Mood::Sleepy, 0, 1500, "sleepy"},
      {State::Speaking, Mood::Happy, 200, 1500, "speaking + happy"},
      {State::Speaking, Mood::Sad, 120, 1500, "speaking + sad"},
      {State::Listening, Mood::Worried, 0, 1500, "listening + worried"},
  };
  int rc = render_tiles(dir + "/estados.bmp", states, 8);
  if (rc) return rc;
  rc = render_tiles(dir + "/humores.bmp", moods, 12);
  if (rc) return rc;
  return render_robot(dir + "/cabeca.bmp");
}

// --- MQTT (thread do libmosquitto -> frame) ---------------------------------

struct Inbox {
  std::mutex mu;
  bool has_state = false;
  face::State state = face::State::Idle;
  bool has_level = false;
  uint8_t level = 0;
  bool has_mood = false;
  face::Mood mood = face::Mood::Neutral;
  float intensity = 1;
  bool has_gesture = false;
  face::Gesture gesture = face::Gesture::None;
  bool has_look = false;
  float yaw = 0, pitch = 0, seconds = 3;
};

Inbox inbox;
std::atomic<bool> link_up{false};
std::string state_topic, level_topic, mood_topic, gesture_topic, look_topic;

void on_connect(mosquitto* m, void*, int rc) {
  if (rc != 0) return;
  mosquitto_subscribe(m, nullptr, state_topic.c_str(), 1);
  mosquitto_subscribe(m, nullptr, level_topic.c_str(), 0);
  mosquitto_subscribe(m, nullptr, mood_topic.c_str(), 1);
  mosquitto_subscribe(m, nullptr, gesture_topic.c_str(), 0);
  mosquitto_subscribe(m, nullptr, look_topic.c_str(), 0);
  link_up = true;
  std::printf("mqtt conectado\n");
  std::fflush(stdout);
}

void on_disconnect(mosquitto*, void*, int) {
  link_up = false;
  std::printf("mqtt caiu, tentando de novo\n");
}

void on_message(mosquitto*, void*, const mosquitto_message* msg) {
  std::lock_guard<std::mutex> lock(inbox.mu);
  const char* p = (const char*)msg->payload;
  if (state_topic == msg->topic) {
    inbox.state = face::parse_state(p, (size_t)msg->payloadlen);
    inbox.has_state = true;
  } else if (mood_topic == msg->topic) {
    face::parse_mood(p, (size_t)msg->payloadlen, &inbox.mood, &inbox.intensity);
    inbox.has_mood = true;
  } else if (gesture_topic == msg->topic) {
    inbox.gesture = face::parse_gesture(p, (size_t)msg->payloadlen);
    inbox.has_gesture = true;
  } else if (look_topic == msg->topic) {
    inbox.has_look = face::parse_look(p, (size_t)msg->payloadlen, &inbox.yaw, &inbox.pitch, &inbox.seconds);
  } else if (level_topic == msg->topic) {
    char buf[8] = {0};
    memcpy(buf, p, msg->payloadlen < 7 ? msg->payloadlen : 7);
    int v = std::atoi(buf);
    inbox.level = (uint8_t)(v < 0 ? 0 : (v > 255 ? 255 : v));
    inbox.has_level = true;
  }
}

mosquitto* start_mqtt() {
  const std::string prefix = env_or("FACE_TOPIC", "valentina/face");
  state_topic = prefix + "/state";
  level_topic = prefix + "/level";
  mood_topic = prefix + "/mood";
  gesture_topic = prefix + "/gesture";
  look_topic = prefix + "/look";
  const char* host = env_or("FACE_MQTT_HOST", "localhost");
  int port = std::atoi(env_or("FACE_MQTT_PORT", "1883"));

  mosquitto_lib_init();
  mosquitto* m = mosquitto_new("valentina-face-sim", true, nullptr);
  mosquitto_connect_callback_set(m, on_connect);
  mosquitto_disconnect_callback_set(m, on_disconnect);
  mosquitto_message_callback_set(m, on_message);
  mosquitto_reconnect_delay_set(m, 1, 5, false);
  std::printf("mqtt %s:%d, tópicos %s e %s\n", host, port, state_topic.c_str(),
              level_topic.c_str());
  mosquitto_connect_async(m, host, port, 30);
  mosquitto_loop_start(m);
  return m;
}

// FACE_SIM_EYES=1: uma tela com os dois olhos e a boca; 2 (padrão): a cabeça do
// Rémige, um olho por tela e a pose dos servos embaixo.
bool robot_mode() { return std::atoi(env_or("FACE_SIM_EYES", "2")) != 1; }
int sim_w() { return robot_mode() ? kCanvasW : 240; }
int sim_h() { return robot_mode() ? kCanvasH : 240; }

// Ampliação da janela, em pixels físicos por pixel da GC9A01 (1 a 4).
int sim_scale() {
  int v = std::atoi(env_or("FACE_SIM_SCALE", "2"));
  return v < 1 ? 1 : (v > 4 ? 4 : v);
}

// O macOS encaixa janelas redimensionáveis como painel (meia tela). O LovyanGFX
// cria a janela redimensionável; aqui ela vira fixa, no tamanho da escala, no
// centro da tela. Escala 1 = um pixel físico por pixel da GC9A01 (numa tela
// Retina, ~2,7 cm: perto dos ~3,2 cm reais); 2 = o dobro.
//
// Só pode rodar na thread principal (o AppKit derruba o app se não for).
// Devolve true quando a janela já existe e foi ajustada.
bool fix_window(int scale) {
  SDL_Window* w = nullptr;
  for (Uint32 id = 1; id < 8 && !w; ++id) w = SDL_GetWindowFromID(id);
  if (!w || !SDL_GetRenderer(w)) return false;
  int pw, ph, dw, dh;
  SDL_GetWindowSize(w, &pw, &ph);
  SDL_GetRendererOutputSize(SDL_GetRenderer(w), &dw, &dh);
  const float density = pw > 0 ? (float)dw / pw : 1.0f;  // 2 em tela Retina
  const int ww = (int)(sim_w() * scale / density), wh = (int)(sim_h() * scale / density);
  SDL_SetWindowResizable(w, SDL_FALSE);
  SDL_SetWindowSize(w, ww, wh);
  SDL_SetWindowPosition(w, SDL_WINDOWPOS_CENTERED, SDL_WINDOWPOS_CENTERED);
  std::printf("janela %dx%d pontos (escala %d, densidade %.0fx)\n", ww, wh, scale, density);
  std::fflush(stdout);
  return true;
}

LGFX lcd(sim_w(), sim_h(), sim_scale());
lgfx::LGFX_Sprite frame(&lcd);
lgfx::LGFX_Sprite eye_sprite(&frame);
face::Face the_face;

}  // namespace

int user_func(bool* running) {
  lcd.init();
  if (auto* p = (lgfx::Panel_sdl*)lcd.getPanel()) p->setWindowTitle("Remige - cabeca");
  frame.setColorDepth(16);
  frame.createSprite(sim_w(), sim_h());
  eye_sprite.setColorDepth(16);
  eye_sprite.createSprite(240, 240);
  the_face.begin(now_ms(), (uint32_t)time(nullptr));
  mosquitto* m = start_mqtt();
  unsigned levels_seen = 0;
  uint32_t next_report = 0;

  while (*running) {
    const uint32_t t = now_ms();
    the_face.on_link(link_up, t);
    {
      std::lock_guard<std::mutex> lock(inbox.mu);
      if (inbox.has_state) {
        if (inbox.state != the_face.state()) {
          std::printf("estado: %s\n", face::state_name(inbox.state));
          std::fflush(stdout);
        }
        the_face.on_state(inbox.state, t);
        inbox.has_state = false;
      }
      if (inbox.has_mood) {
        std::printf("humor: %s (%.2f)\n", face::mood_name(inbox.mood), inbox.intensity);
        std::fflush(stdout);
        the_face.on_mood(inbox.mood, inbox.intensity, t);
        inbox.has_mood = false;
      }
      if (inbox.has_gesture) {
        std::printf("gesto: %s\n", face::gesture_name(inbox.gesture));
        std::fflush(stdout);
        the_face.on_gesture(inbox.gesture, t);
        inbox.has_gesture = false;
      }
      if (inbox.has_look) {
        std::printf("olhar: girar %.0f, acenar %.0f por %.1f s\n", inbox.yaw, inbox.pitch, inbox.seconds);
        std::fflush(stdout);
        the_face.on_look(inbox.yaw, inbox.pitch, inbox.seconds, t);
        inbox.has_look = false;
      }
      if (inbox.has_level) {
        ++levels_seen;
        the_face.on_level(inbox.level, t);
        inbox.has_level = false;
      }
    }
    if (t >= next_report) {
      if (levels_seen) std::printf("level: %u mensagens no último segundo\n", levels_seen);
      std::fflush(stdout);
      levels_seen = 0;
      next_report = t + 1000;
    }
    if (robot_mode()) {
      the_face.tick(t);
      compose(frame, eye_sprite, the_face, t);
    } else {
      the_face.render(frame, t);
      mask_round(frame);
    }
    frame.pushSprite(0, 0);
    std::this_thread::sleep_for(std::chrono::milliseconds(16));
  }
  mosquitto_loop_stop(m, true);
  mosquitto_destroy(m);
  mosquitto_lib_cleanup();
  return 0;
}

int main(int argc, char** argv) {
  if (argc >= 3 && std::strcmp(argv[1], "--render") == 0) return render_sheet(argv[2]);
  // Como Panel_sdl::main, mas ajustando a janela aqui, na thread principal.
  if (lgfx::Panel_sdl::setup() != 0) return 1;
  bool running = true;
  SDL_Thread* thread = SDL_CreateThread((SDL_ThreadFunction)user_func, "face", &running);
  bool fixed = false;
  uint32_t check_at = 0;
  while (lgfx::Panel_sdl::loop() == 0) {
    if (!fixed && (fixed = fix_window(sim_scale()))) check_at = now_ms() + 1500;
    if (check_at && now_ms() >= check_at) {  // o macOS não pode ter mexido nela
      check_at = 0;
      int w = 0, h = 0;
      if (SDL_Window* win = SDL_GetWindowFromID(1) ?: SDL_GetWindowFromID(2)) {
        SDL_GetWindowSize(win, &w, &h);
      }
      std::printf("janela confirmada: %dx%d pontos\n", w, h);
      std::fflush(stdout);
    }
  }
  running = false;
  SDL_WaitThread(thread, nullptr);
  return lgfx::Panel_sdl::close();
}
