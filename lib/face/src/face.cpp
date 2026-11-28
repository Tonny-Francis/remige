#include "face.h"

#include <math.h>
#include <string.h>

namespace face {

namespace {

constexpr int kW = 240, kH = 240, kCx = 120;
constexpr int kEyeY = 100, kEyeDx = 38, kEyeW = 50, kEyeH = 70, kEyeR = 18;
constexpr int kGazeX = 14, kGazeY = 10;
constexpr int kMouthY = 172;
constexpr uint32_t kBlinkMs = 160;
constexpr uint32_t kLevelTimeoutMs = 300;  // sem `level` por isso, a boca fecha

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

float approach(float cur, float target, float rate, float dt) {
  return cur + (target - cur) * (1.0f - expf(-rate * dt));
}

float clamp01(float v) { return v < 0 ? 0 : (v > 1 ? 1 : v); }

uint32_t rgb(const Rgb& c, float k = 1.0f) {
  auto ch = [k](float v) { return (uint8_t)(clamp01(v * k / 255.0f) * 255.0f); };
  return lgfx::color888(ch(c.r), ch(c.g), ch(c.b));
}

}  // namespace

State parse_state(const char* payload, size_t len) {
  // Payload pequeno e de formato fixo: {"state": "speaking"}. Sem lib de JSON.
  char buf[96];
  size_t n = len < sizeof(buf) - 1 ? len : sizeof(buf) - 1;
  memcpy(buf, payload, n);
  buf[n] = 0;
  const char* key = strstr(buf, "\"state\"");
  if (!key) return State::Idle;
  const char* colon = strchr(key + 7, ':');
  if (!colon) return State::Idle;
  const char* open = strchr(colon, '"');
  if (!open) return State::Idle;
  const char* close = strchr(open + 1, '"');
  if (!close) return State::Idle;
  size_t vlen = (size_t)(close - open - 1);
  static const struct { const char* name; State s; } kNames[] = {
      {"idle", State::Idle},         {"awake", State::Awake},       {"listening", State::Listening},
      {"thinking", State::Thinking}, {"speaking", State::Speaking}, {"error", State::Error},
      {"offline", State::Offline},
  };
  for (const auto& e : kNames) {
    if (strlen(e.name) == vlen && strncmp(open + 1, e.name, vlen) == 0) return e.s;
  }
  return State::Idle;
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

void Face::begin(uint32_t now_ms, uint32_t seed) {
  rng_ = seed ? seed : 1;
  last_ms_ = now_ms;
  state_since_ = now_ms;
  blink_at_ = now_ms + 2000;
  next_look_ = now_ms + 1500;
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
  gaze_x_ = approach(gaze_x_, gx, 12.0f, dt);
  gaze_y_ = approach(gaze_y_, gy, 12.0f, dt);

  // abertura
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
  open_target_ = open;
  open_ = approach(open_, open_target_, 14.0f, dt);

  // piscar (dormindo não pisca)
  if (s != State::Offline && now_ms >= blink_at_ + kBlinkMs) {
    blink_at_ = now_ms + 2500 + (uint32_t)(rnd() * 3500);
  }

  Rgb c = color_of(s);
  hue_r_ = approach(hue_r_, c.r, 8.0f, dt);
  hue_g_ = approach(hue_g_, c.g, 8.0f, dt);
  hue_b_ = approach(hue_b_, c.b, 8.0f, dt);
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

  gfx.fillScreen(TFT_BLACK);

  // ouvindo: anel na borda, pulsando
  if (s == State::Listening) {
    float k = 0.35f + 0.25f * (0.5f + 0.5f * sinf(t * 4.0f));
    gfx.fillArc(kCx, kH / 2, 117, 112, 0, 360, rgb(hue, k));
  }

  // olhos
  float blink = 1.0f;
  if (s != State::Offline && now_ms >= blink_at_ && now_ms < blink_at_ + kBlinkMs) {
    float p = (now_ms - blink_at_) / (float)kBlinkMs;
    blink = 1.0f - sinf(p * 3.14159f);
  }
  const int h = (int)fmaxf(5.0f, kEyeH * open_ * blink);
  const int ox = (int)(gaze_x_ * kGazeX), oy = (int)(gaze_y_ * kGazeY);
  for (int side = -1; side <= 1; side += 2) {
    int cx = kCx + side * kEyeDx + ox;
    int cy = kEyeY + oy;
    int r = h < 2 * kEyeR ? h / 2 : kEyeR;
    gfx.fillRoundRect(cx - kEyeW / 2, cy - h / 2, kEyeW, h, r, ink);
  }

  // boca
  switch (s) {
    case State::Speaking: {
      int w = 30 + (int)(30 * level_), mh = 6 + (int)(34 * level_);
      int r = (w < mh ? w : mh) / 2;
      gfx.fillRoundRect(kCx - w / 2, kMouthY - mh / 2, w, mh, r, ink);
      break;
    }
    case State::Idle:
      gfx.fillArc(kCx, kMouthY - 30, 33, 28, 40, 140, ink);
      break;
    case State::Awake:
      gfx.fillArc(kCx, kMouthY - 32, 38, 32, 30, 150, ink);
      break;
    case State::Listening:
      gfx.fillArc(kCx, kMouthY - 26, 27, 23, 55, 125, ink);
      break;
    case State::Thinking:
      for (int i = 0; i < 3; ++i) {
        float b = sinf(t * 6.0f - i * 0.9f);
        int dy = b > 0 ? (int)(-8 * b) : 0;
        gfx.fillCircle(kCx - 18 + i * 18, kMouthY + dy, 5, ink);
      }
      break;
    case State::Error:
      gfx.fillRoundRect(kCx - 16, kMouthY - 3, 32, 6, 3, ink);
      break;
    case State::Offline: {
      // "z" subindo devagar
      gfx.setTextColor(ink);
      gfx.setFont(&fonts::FreeSansBold9pt7b);
      for (int i = 0; i < 3; ++i) {
        float p = fmodf(t * 0.4f + i / 3.0f, 1.0f);
        gfx.setTextSize(1.0f + p);
        gfx.drawString("z", 150 + (int)(30 * p), 80 - (int)(40 * p));
      }
      gfx.setTextSize(1);
      break;
    }
  }
}

}  // namespace face
