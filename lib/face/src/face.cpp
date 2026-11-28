#include "face.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

namespace face {

namespace {

constexpr int kH = 240, kCx = 120;
constexpr int kEyeY = 100, kEyeDx = 38, kEyeW = 50, kEyeH = 70, kEyeR = 18;
constexpr int kGazeX = 14, kGazeY = 10;
constexpr int kMouthY = 172;
constexpr uint32_t kBlinkMs = 160;
constexpr uint32_t kLevelTimeoutMs = 300;  // sem `level` por isso, a boca fecha
constexpr uint32_t kBg = 0;                // fundo preto (as pálpebras são "fundo")

struct Rgb { float r, g, b; };

Rgb color_of(State s) {
  switch (s) {
    case State::Awake: return {120, 240, 255};
    case State::Listening: return {80, 200, 255};
    case State::Thinking: return {170, 130, 255};
    case State::Error: return {255, 170, 60};
    case State::Offline: return {70, 80, 90};
    case State::Idle:
    case State::Speaking:
    default: return {64, 220, 200};
  }
}

//                       top   tilt  bottom sc_l  sc_r  dy_l dy_r smile open  tint r,g,b      k
const Look kLooks[] = {
    /* Neutral   */ {0.00f, 0.0f, 0.00f, 1.00f, 1.00f, 0, 0, 0.5f, 0.0f, 0, 0, 0, 0},
    /* Happy     */ {0.00f, 0.0f, 0.50f, 1.05f, 1.05f, 0, 0, 1.0f, 0.0f, 255, 220, 120, 0.15f},
    /* Sad       */ {0.35f, -0.6f, 0.00f, 0.95f, 0.95f, 6, 6, -0.7f, 0.0f, 90, 140, 255, 0.35f},
    /* Surprised */ {0.00f, 0.0f, 0.00f, 1.25f, 1.25f, -4, -4, 0.0f, 1.0f, 0, 0, 0, 0},
    /* Angry     */ {0.40f, 0.8f, 0.10f, 1.00f, 1.00f, 0, 0, -0.4f, 0.0f, 255, 70, 60, 0.8f},
    /* Curious   */ {0.15f, 0.0f, 0.00f, 0.85f, 1.20f, 4, -4, 0.2f, 0.0f, 0, 0, 0, 0},
    /* Proud     */ {0.25f, -0.1f, 0.30f, 1.00f, 1.00f, 0, 0, 1.0f, 0.0f, 255, 200, 80, 0.7f},
    /* Worried   */ {0.25f, -0.4f, 0.00f, 1.05f, 1.05f, -2, -2, -0.25f, 0.0f, 170, 170, 255, 0.2f},
    /* Sleepy    */ {0.55f, -0.1f, 0.05f, 1.00f, 1.00f, 4, 4, 0.1f, 0.0f, 0, 0, 0, 0},
};
static_assert(sizeof(kLooks) / sizeof(kLooks[0]) == (size_t)Mood::Count, "um Look por humor");

const char* const kMoodNames[] = {"neutral", "happy",   "sad",     "surprised", "angry",
                                  "curious", "proud",   "worried", "sleepy"};
static_assert(sizeof(kMoodNames) / sizeof(kMoodNames[0]) == (size_t)Mood::Count, "um nome por humor");

float approach(float cur, float target, float rate, float dt) {
  return cur + (target - cur) * (1.0f - expf(-rate * dt));
}

float clamp01(float v) { return v < 0 ? 0 : (v > 1 ? 1 : v); }

uint32_t rgb(const Rgb& c, float k = 1.0f) {
  auto ch = [k](float v) { return (uint8_t)(clamp01(v * k / 255.0f) * 255.0f); };
  return lgfx::color888(ch(c.r), ch(c.g), ch(c.b));
}

// Valor do campo `"key": "..."` ou `"key": 0.7` num JSON pequeno e plano.
// Devolve o começo do valor (depois das aspas, se houver) e o tamanho.
bool json_field(const char* buf, const char* key, const char** val, size_t* vlen) {
  char pat[24];
  snprintf(pat, sizeof(pat), "\"%s\"", key);
  const char* k = strstr(buf, pat);
  if (!k) return false;
  const char* p = strchr(k + strlen(pat), ':');
  if (!p) return false;
  ++p;
  while (*p == ' ') ++p;
  if (*p == '"') {
    const char* end = strchr(p + 1, '"');
    if (!end) return false;
    *val = p + 1;
    *vlen = (size_t)(end - p - 1);
    return true;
  }
  const char* end = p;
  while (*end && *end != ',' && *end != '}' && *end != ' ') ++end;
  *val = p;
  *vlen = (size_t)(end - p);
  return *vlen > 0;
}

void to_cstr(const char* payload, size_t len, char* buf, size_t cap) {
  size_t n = len < cap - 1 ? len : cap - 1;
  memcpy(buf, payload, n);
  buf[n] = 0;
}

Look mix(const Look& a, const Look& b, float k) {
  auto m = [k](float x, float y) { return x + (y - x) * k; };
  return {m(a.lid_top, b.lid_top),   m(a.lid_tilt, b.lid_tilt), m(a.lid_bottom, b.lid_bottom),
          m(a.scale_l, b.scale_l),   m(a.scale_r, b.scale_r),   m(a.dy_l, b.dy_l),
          m(a.dy_r, b.dy_r),         m(a.smile, b.smile),       m(a.mouth_open, b.mouth_open),
          b.tint_r,                  b.tint_g,                  b.tint_b,
          m(a.tint_k, b.tint_k)};
}

}  // namespace

const Look& look_of(Mood m) {
  size_t i = (size_t)m < (size_t)Mood::Count ? (size_t)m : 0;
  return kLooks[i];
}

State parse_state(const char* payload, size_t len) {
  char buf[96];
  to_cstr(payload, len, buf, sizeof(buf));
  const char* v;
  size_t vlen;
  if (!json_field(buf, "state", &v, &vlen)) return State::Idle;
  static const struct { const char* name; State s; } kNames[] = {
      {"idle", State::Idle},         {"awake", State::Awake},       {"listening", State::Listening},
      {"thinking", State::Thinking}, {"speaking", State::Speaking}, {"error", State::Error},
      {"offline", State::Offline},
  };
  for (const auto& e : kNames) {
    if (strlen(e.name) == vlen && strncmp(v, e.name, vlen) == 0) return e.s;
  }
  return State::Idle;
}

void parse_mood(const char* payload, size_t len, Mood* mood, float* intensity) {
  char buf[128];
  to_cstr(payload, len, buf, sizeof(buf));
  *mood = Mood::Neutral;
  *intensity = 1.0f;
  const char* v;
  size_t vlen;
  if (json_field(buf, "mood", &v, &vlen)) {
    for (size_t i = 0; i < (size_t)Mood::Count; ++i) {
      if (strlen(kMoodNames[i]) == vlen && strncmp(v, kMoodNames[i], vlen) == 0) {
        *mood = (Mood)i;
        break;
      }
    }
  }
  if (json_field(buf, "intensity", &v, &vlen)) *intensity = clamp01((float)atof(v));
}

const char* state_name(State s) {
  switch (s) {
    case State::Idle: return "idle";
    case State::Awake: return "awake";
    case State::Listening: return "listening";
    case State::Thinking: return "thinking";
    case State::Speaking: return "speaking";
    case State::Error: return "error";
    case State::Offline: return "offline";
  }
  return "idle";
}

const char* mood_name(Mood m) {
  return (size_t)m < (size_t)Mood::Count ? kMoodNames[(size_t)m] : "neutral";
}

void Face::begin(uint32_t now_ms, uint32_t seed) {
  rng_ = seed ? seed : 1;
  last_ms_ = now_ms;
  state_since_ = now_ms;
  blink_at_ = now_ms + 2000;
  next_look_ = now_ms + 1500;
  look_ = look_of(Mood::Neutral);
  Rgb c = color_of(State::Offline);
  hue_r_ = c.r, hue_g_ = c.g, hue_b_ = c.b;
}

float Face::rnd() {
  rng_ ^= rng_ << 13;
  rng_ ^= rng_ >> 17;
  rng_ ^= rng_ << 5;
  return (rng_ >> 8) / 16777216.0f;
}

State Face::shown_state() const { return link_up_ ? state_ : State::Offline; }

void Face::on_state(State s, uint32_t now_ms) {
  if (s == state_) return;
  state_ = s;
  state_since_ = now_ms;
  if (s != State::Speaking) level_target_ = 0;
}

void Face::on_mood(Mood m, float intensity, uint32_t) {
  mood_ = (size_t)m < (size_t)Mood::Count ? m : Mood::Neutral;
  mood_k_ = clamp01(intensity);
}

void Face::on_level(uint8_t level, uint32_t now_ms) {
  level_target_ = level / 255.0f;
  level_at_ = now_ms;
}

void Face::on_link(bool up, uint32_t now_ms) {
  if (up == link_up_) return;
  link_up_ = up;
  state_since_ = now_ms;
}

void Face::update(uint32_t now_ms, float dt) {
  const State s = shown_state();
  const float t = (now_ms - state_since_) / 1000.0f;

  // voz: abre rápido, fecha mais devagar; sem mensagem, fecha sozinha
  if (now_ms - level_at_ > kLevelTimeoutMs || s != State::Speaking) level_target_ = 0;
  level_ = approach(level_, level_target_, level_target_ > level_ ? 30.0f : 10.0f, dt);

  // olhar
  float gx = 0, gy = 0;
  switch (s) {
    case State::Idle:
      if (now_ms >= next_look_) {
        look_x_ = (rnd() * 2 - 1) * 0.8f;
        look_y_ = (rnd() * 2 - 1) * 0.5f;
        next_look_ = now_ms + 1500 + (uint32_t)(rnd() * 2500);
      }
      gx = look_x_, gy = look_y_;
      break;
    case State::Awake: gx = 0, gy = -0.1f; break;
    case State::Listening: gx = 0.08f * sinf(t * 1.3f), gy = -0.1f; break;
    case State::Thinking: gx = 0.6f + 0.15f * sinf(t * 2.0f), gy = -0.75f; break;
    case State::Speaking:
      if (now_ms >= next_look_) {
        look_x_ = (rnd() * 2 - 1) * 0.25f;
        look_y_ = (rnd() * 2 - 1) * 0.15f;
        next_look_ = now_ms + 700 + (uint32_t)(rnd() * 1200);
      }
      gx = look_x_, gy = look_y_;
      break;
    case State::Error:
      gx = t < 0.6f ? 0.5f * sinf(t * 40.0f) : 0, gy = 0.2f;
      break;
    case State::Offline: gx = 0, gy = 0.4f; break;
  }
  if (mood_ == Mood::Sad || mood_ == Mood::Sleepy) gy += 0.3f * mood_k_;  // olhar baixo
  gaze_x_ = approach(gaze_x_, gx, 12.0f, dt);
  gaze_y_ = approach(gaze_y_, gy, 12.0f, dt);

  // abertura pelo estado; o humor entra pelas pálpebras
  float open = 0.85f;
  switch (s) {
    case State::Idle: open = 0.85f; break;
    case State::Awake: open = t < 0.4f ? 1.15f : 1.0f; break;
    case State::Listening: open = 1.0f; break;
    case State::Thinking: open = 0.7f; break;
    case State::Speaking: open = 0.9f - 0.2f * level_; break;
    case State::Error: open = 0.75f; break;
    case State::Offline: open = 0.06f; break;
  }
  open_ = approach(open_, open, 14.0f, dt);

  // humor: o alvo é o neutro puxado para o humor pela intensidade
  const Look& neutral = look_of(Mood::Neutral);
  const Look target = s == State::Offline ? neutral : mix(neutral, look_of(mood_), mood_k_);
  const float r = 7.0f;
  look_.lid_top = approach(look_.lid_top, target.lid_top, r, dt);
  look_.lid_tilt = approach(look_.lid_tilt, target.lid_tilt, r, dt);
  look_.lid_bottom = approach(look_.lid_bottom, target.lid_bottom, r, dt);
  look_.scale_l = approach(look_.scale_l, target.scale_l, r, dt);
  look_.scale_r = approach(look_.scale_r, target.scale_r, r, dt);
  look_.dy_l = approach(look_.dy_l, target.dy_l, r, dt);
  look_.dy_r = approach(look_.dy_r, target.dy_r, r, dt);
  look_.smile = approach(look_.smile, target.smile, r, dt);
  look_.mouth_open = approach(look_.mouth_open, target.mouth_open, r, dt);
  look_.tint_k = approach(look_.tint_k, target.tint_k, r, dt);
  if (target.tint_k > 0) {
    look_.tint_r = target.tint_r, look_.tint_g = target.tint_g, look_.tint_b = target.tint_b;
  }

  // piscar (dormindo não pisca)
  if (s != State::Offline && now_ms >= blink_at_ + kBlinkMs) {
    blink_at_ = now_ms + 2500 + (uint32_t)(rnd() * 3500);
  }

  Rgb c = color_of(s);
  const float k = look_.tint_k;
  c = {c.r + (look_.tint_r - c.r) * k, c.g + (look_.tint_g - c.g) * k,
       c.b + (look_.tint_b - c.b) * k};
  hue_r_ = approach(hue_r_, c.r, 8.0f, dt);
  hue_g_ = approach(hue_g_, c.g, 8.0f, dt);
  hue_b_ = approach(hue_b_, c.b, 8.0f, dt);
}

void Face::draw_eye(lgfx::LovyanGFX& gfx, int side, int cx, int cy, int w, int h, uint32_t ink) {
  const int x0 = cx - w / 2, x1 = x0 + w, top = cy - h / 2, bottom = top + h;
  const int r = h < 2 * kEyeR ? h / 2 : kEyeR;
  gfx.fillRoundRect(x0, top, w, h, r, ink);
  if (h < 12) return;  // fechado: pálpebra não faz sentido

  // As pálpebras só podem apagar este olho, não o vizinho.
  gfx.setClipRect(x0 - 1, top - 1, w + 2, h + 2);

  // Pálpebra de cima: um quadrilátero cor de fundo com a borda de baixo inclinada.
  // side -1 = olho da esquerda (canto de dentro à direita); +1 = da direita.
  const float base = top + look_.lid_top * h;
  const float d = look_.lid_tilt * h * 0.35f;
  const float y_inner = base + d, y_outer = base - d;
  if (y_inner > top + 0.5f || y_outer > top + 0.5f) {
    const float yl = side < 0 ? y_outer : y_inner;  // y na borda esquerda do olho
    const float yr = side < 0 ? y_inner : y_outer;  // y na borda direita
    const int ax = x0 - 2, bx = x1 + 2, ty = top - 2;
    gfx.fillTriangle(ax, ty, bx, ty, bx, (int)yr, kBg);
    gfx.fillTriangle(ax, ty, bx, (int)yr, ax, (int)yl, kBg);
  }

  // Pálpebra de baixo: um círculo grande cor de fundo subindo por baixo -> olho sorrindo.
  if (look_.lid_bottom > 0.01f) {
    const int R = (int)(w * 0.75f);
    const int ccy = bottom + R - (int)(look_.lid_bottom * h);
    gfx.fillCircle(cx, ccy, R, kBg);
  }
  gfx.clearClipRect();
}

void Face::draw_mouth(lgfx::LovyanGFX& gfx, float t, uint32_t ink) {
  const State s = shown_state();
  switch (s) {
    case State::Speaking: {
      // largura segue o humor (sorrindo, mais larga), altura segue a voz
      int w = 30 + (int)(30 * level_) + (int)(10 * look_.smile);
      int mh = 6 + (int)(34 * level_);
      int r = (w < mh ? w : mh) / 2;
      gfx.fillRoundRect(kCx - w / 2, kMouthY - mh / 2, w, mh, r, ink);
      return;
    }
    case State::Thinking:
      for (int i = 0; i < 3; ++i) {
        float b = sinf(t * 6.0f - i * 0.9f);
        int dy = b > 0 ? (int)(-8 * b) : 0;
        gfx.fillCircle(kCx - 18 + i * 18, kMouthY + dy, 5, ink);
      }
      return;
    case State::Error:
      gfx.fillRoundRect(kCx - 16, kMouthY - 3, 32, 6, 3, ink);
      return;
    case State::Offline: {
      gfx.setTextColor(ink);
      gfx.setFont(&fonts::FreeSansBold9pt7b);
      for (int i = 0; i < 3; ++i) {
        float p = fmodf(t * 0.4f + i / 3.0f, 1.0f);
        gfx.setTextSize(1.0f + p);
        gfx.drawString("z", 150 + (int)(30 * p), 80 - (int)(40 * p));
      }
      gfx.setTextSize(1);
      return;
    }
    case State::Idle:
    case State::Awake:
    case State::Listening:
      break;
  }

  // Repouso, despertar e escuta: a boca é do humor.
  if (look_.mouth_open > 0.3f) {
    const int r = 6 + (int)(10 * look_.mouth_open);
    gfx.fillArc(kCx, kMouthY, r, r - 5, 0, 360, ink);
    return;
  }
  float smile = look_.smile + (s == State::Awake ? 0.3f : 0.0f);
  if (s == State::Listening) smile *= 0.7f;
  if (smile > 1) smile = 1;
  const float a = 15 + 45 * fabsf(smile);  // meia abertura do arco, em graus
  if (smile >= 0) {
    gfx.fillArc(kCx, kMouthY - 30, 33, 28, 90 - a, 90 + a, ink);
  } else {
    gfx.fillArc(kCx, kMouthY + 34, 33, 28, 270 - a, 270 + a, ink);
  }
}

void Face::render(lgfx::LovyanGFX& gfx, uint32_t now_ms) {
  float dt = (now_ms - last_ms_) / 1000.0f;
  if (dt < 0 || dt > 0.25f) dt = 0.25f;
  last_ms_ = now_ms;
  update(now_ms, dt);

  const State s = shown_state();
  const float t = (now_ms - state_since_) / 1000.0f;
  const Rgb hue{hue_r_, hue_g_, hue_b_};
  const uint32_t ink = rgb(hue);

  gfx.fillScreen(kBg);

  // ouvindo: anel na borda, pulsando
  if (s == State::Listening) {
    float k = 0.35f + 0.25f * (0.5f + 0.5f * sinf(t * 4.0f));
    gfx.fillArc(kCx, kH / 2, 117, 112, 0, 360, rgb(hue, k));
  }

  float blink = 1.0f;
  if (s != State::Offline && now_ms >= blink_at_ && now_ms < blink_at_ + kBlinkMs) {
    float p = (now_ms - blink_at_) / (float)kBlinkMs;
    blink = 1.0f - sinf(p * 3.14159f);
  }
  const int ox = (int)(gaze_x_ * kGazeX), oy = (int)(gaze_y_ * kGazeY);
  for (int side = -1; side <= 1; side += 2) {
    const float sc = side < 0 ? look_.scale_l : look_.scale_r;
    const float dy = side < 0 ? look_.dy_l : look_.dy_r;
    const int w = (int)(kEyeW * sc);
    const int h = (int)fmaxf(5.0f, kEyeH * sc * open_ * blink);
    draw_eye(gfx, side, kCx + side * kEyeDx + ox, kEyeY + oy + (int)dy, w, h, ink);
  }

  draw_mouth(gfx, t, ink);
}

}  // namespace face
