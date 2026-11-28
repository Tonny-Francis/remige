// Cabeça do Rémige no ESP32-S3: olhos em GC9A01 (240x240, SPI) e servos da cabeça.
// Protocolo: docs/protocolo-rosto.md. Desenho e pose: lib/face (o mesmo do simulador).
//
// FACE_EYES 1: uma tela com os dois olhos e a boca.
// FACE_EYES 2: uma tela por olho, no mesmo SPI. Na inicialização as duas telas
//   recebem os mesmos comandos (os dois CS em baixo); depois cada frame seleciona
//   uma tela de cada vez.
// FACE_SERVOS 1: a pose do rosto vira posição dos servos, 50 vezes por segundo.
#include <Arduino.h>
#include <PubSubClient.h>
#include <WiFi.h>

#ifndef LGFX_USE_V1
#define LGFX_USE_V1
#endif
#include <LovyanGFX.hpp>

#if __has_include("face_config.h")
#include "face_config.h"
#else
#warning "include/face_config.h ausente: usando face_config.example.h (não conecta em nada)"
#include "face_config.example.h"
#endif

#ifndef FACE_EYES
#define FACE_EYES 1
#endif
#ifndef FACE_SERVOS
#define FACE_SERVOS 0
#endif

#include "face.h"
#include "head_joints.h"
#include "servo_bus.h"

namespace {

class FaceDisplay : public lgfx::LGFX_Device {
  lgfx::Panel_GC9A01 panel_;
  lgfx::Bus_SPI bus_;
  lgfx::Light_PWM light_;

 public:
  FaceDisplay() {
    {
      auto cfg = bus_.config();
      cfg.spi_host = SPI2_HOST;
      cfg.spi_mode = 0;
      cfg.freq_write = FACE_SPI_HZ;
      cfg.freq_read = 16000000;
      cfg.spi_3wire = true;
      cfg.use_lock = true;
      cfg.dma_channel = SPI_DMA_CH_AUTO;
      cfg.pin_sclk = FACE_PIN_SCLK;
      cfg.pin_mosi = FACE_PIN_MOSI;
      cfg.pin_miso = -1;
      cfg.pin_dc = FACE_PIN_DC;
      bus_.config(cfg);
      panel_.setBus(&bus_);
    }
    {
      auto cfg = panel_.config();
      // Com duas telas, quem mexe nos CS é o loop (select_eye).
      cfg.pin_cs = FACE_EYES == 2 ? -1 : FACE_PIN_CS;
      cfg.pin_rst = FACE_PIN_RST;
      cfg.pin_busy = -1;
      cfg.panel_width = 240;
      cfg.panel_height = 240;
      cfg.invert = FACE_INVERT;
      cfg.readable = false;
      cfg.bus_shared = false;
      panel_.config(cfg);
    }
    if (FACE_PIN_BL >= 0) {
      auto cfg = light_.config();
      cfg.pin_bl = FACE_PIN_BL;
      cfg.freq = 44100;
      cfg.pwm_channel = 7;
      light_.config(cfg);
      panel_.setLight(&light_);
    }
    setPanel(&panel_);
  }
};

FaceDisplay lcd;
lgfx::LGFX_Sprite frame(&lcd);
face::Face the_face;

WiFiClient net;
PubSubClient mqtt(net);
String state_topic, level_topic, mood_topic, gesture_topic, look_topic, client_id;
uint32_t next_try_ms = 0;

constexpr uint32_t kFrameMs = 33;  // ~30 fps; cada tela leva ~23 ms a 40 MHz, então com 2 telas fica ~20 fps
constexpr uint32_t kServoMs = 20;  // 50 Hz
constexpr uint32_t kRetryMs = 3000;

#if FACE_EYES == 2
// side -1 = esquerdo, +1 = direito, 0 = os dois (inicialização)
void select_eye(int side) {
  digitalWrite(FACE_PIN_CS, side <= 0 ? LOW : HIGH);
  digitalWrite(FACE_PIN_CS2, side >= 0 ? LOW : HIGH);
}
#endif

#if FACE_SERVOS
HardwareSerial& bus = Serial1;

void bus_send(const uint8_t* data, size_t n) {
  if (!n) return;
  digitalWrite(PLACA_SERVO_DIR, HIGH);  // transmite
  bus.write(data, n);
  bus.flush();
  digitalWrite(PLACA_SERVO_DIR, LOW);   // volta a ouvir
}

void servos_begin() {
  pinMode(PLACA_SERVO_DIR, OUTPUT);
  digitalWrite(PLACA_SERVO_DIR, LOW);
  bus.begin(FACE_SERVO_BAUD, SERIAL_8N1, PLACA_SERVO_RX, PLACA_SERVO_TX);
  uint8_t buf[16];
  for (const auto& j : servo::kSts) bus_send(buf, servo::write_torque(buf, sizeof buf, j.id, true));
  for (const auto& j : servo::kScs) bus_send(buf, servo::write_torque(buf, sizeof buf, j.id, true));
}

void servos_update(const face::Pose& p) {
  uint8_t buf[64];
  const float sts[] = {p.neck, p.pitch, p.yaw};
  const float scs[] = {p.roll, p.ant_l, p.ant_r};
  bus_send(buf, servo::sync_goal(buf, sizeof buf, servo::kSts, sts, 3, 0));
  bus_send(buf, servo::sync_goal(buf, sizeof buf, servo::kScs, scs, 3, 0));
}
#endif

void on_message(char* topic, byte* payload, unsigned int len) {
  const uint32_t now = millis();
  const char* p = (const char*)payload;
  if (state_topic == topic) {
    the_face.on_state(face::parse_state(p, len), now);
  } else if (mood_topic == topic) {
    face::Mood mood;
    float intensity;
    face::parse_mood(p, len, &mood, &intensity);
    the_face.on_mood(mood, intensity, now);
  } else if (level_topic == topic) {
    char buf[8] = {0};
    memcpy(buf, payload, len < 7 ? len : 7);
    int v = atoi(buf);
    the_face.on_level((uint8_t)constrain(v, 0, 255), now);
  } else if (gesture_topic == topic) {
    the_face.on_gesture(face::parse_gesture(p, len), now);
  } else if (look_topic == topic) {
    float yaw, pitch, seconds;
    if (face::parse_look(p, len, &yaw, &pitch, &seconds)) the_face.on_look(yaw, pitch, seconds, now);
  }
}

// Nunca bloqueia o desenho: tenta conectar a cada kRetryMs e volta.
void keep_link(uint32_t now) {
  if (WiFi.status() != WL_CONNECTED) {
    if (now >= next_try_ms) {
      WiFi.disconnect();
      WiFi.begin(FACE_WIFI_SSID, FACE_WIFI_PASS);
      next_try_ms = now + 10000;  // o Wi-Fi demora mais que o MQTT
    }
    return;
  }
  if (mqtt.connected()) {
    mqtt.loop();
    return;
  }
  if (now < next_try_ms) return;
  next_try_ms = now + kRetryMs;
  const char* user = FACE_MQTT_USER[0] ? FACE_MQTT_USER : nullptr;
  const char* pass = FACE_MQTT_PASS[0] ? FACE_MQTT_PASS : nullptr;
  if (mqtt.connect(client_id.c_str(), user, pass)) {
    mqtt.subscribe(state_topic.c_str(), 1);
    mqtt.subscribe(level_topic.c_str(), 0);
    mqtt.subscribe(mood_topic.c_str(), 1);
    mqtt.subscribe(gesture_topic.c_str(), 0);
    mqtt.subscribe(look_topic.c_str(), 0);
    Serial.println("mqtt conectado");
  } else {
    Serial.printf("mqtt falhou (%d)\n", mqtt.state());
  }
}

}  // namespace

void setup() {
  Serial.begin(115200);
#if FACE_EYES == 2
  pinMode(FACE_PIN_CS, OUTPUT);
  pinMode(FACE_PIN_CS2, OUTPUT);
  select_eye(0);  // as duas telas ouvem a inicialização
#endif
  lcd.init();
  lcd.setBrightness(FACE_BRIGHTNESS);
  lcd.fillScreen(TFT_BLACK);

  frame.setPsram(psramFound());
  frame.setColorDepth(16);
  if (!frame.createSprite(240, 240)) {
    // Sem PSRAM e com pouca RAM: 8 bits cabe com folga e ainda fica bonito.
    frame.setColorDepth(8);
    frame.createSprite(240, 240);
  }

  String prefix = FACE_TOPIC;
  state_topic = prefix + "/state";
  level_topic = prefix + "/level";
  mood_topic = prefix + "/mood";
  gesture_topic = prefix + "/gesture";
  look_topic = prefix + "/look";
  client_id = "valentina-face-" + String((uint32_t)ESP.getEfuseMac(), HEX);

  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);  // com sleep o `level` chega em rajadas
  mqtt.setServer(FACE_MQTT_HOST, FACE_MQTT_PORT);
  mqtt.setCallback(on_message);
  mqtt.setKeepAlive(15);

  the_face.begin(millis(), esp_random());
#if FACE_SERVOS
  servos_begin();
#endif
}

void loop() {
  static uint32_t last_frame = 0, last_servo = 0;
  const uint32_t now = millis();
  keep_link(now);
  the_face.on_link(WiFi.status() == WL_CONNECTED && mqtt.connected(), now);

  if (now - last_frame >= kFrameMs) {
    last_frame = now;
#if FACE_EYES == 2
    the_face.tick(now);
    for (int side = -1; side <= 1; side += 2) {
      the_face.render_eye(frame, side, now);
      select_eye(side);
      frame.pushSprite(0, 0);
      lcd.waitDMA();  // a tela precisa receber tudo antes de trocar o CS
    }
#else
    the_face.render(frame, now);
    frame.pushSprite(0, 0);
#endif
  }
#if FACE_SERVOS
  if (now - last_servo >= kServoMs) {
    last_servo = now;
    servos_update(the_face.pose());
  }
#endif
  delay(1);
}
