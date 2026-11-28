// Rosto da Valentina no ESP32-S3 + GC9A01 (240x240, SPI).
// Protocolo: docs/22-face-protocol.md. Desenho: lib/face (o mesmo do simulador).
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

#include "face.h"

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
      cfg.pin_cs = FACE_PIN_CS;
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
String state_topic, level_topic, mood_topic, client_id;
uint32_t next_try_ms = 0;

constexpr uint32_t kFrameMs = 33;  // ~30 fps; o SPI a 40 MHz leva ~23 ms por tela
constexpr uint32_t kRetryMs = 3000;

void on_message(char* topic, byte* payload, unsigned int len) {
  const uint32_t now = millis();
  if (state_topic == topic) {
    the_face.on_state(face::parse_state((const char*)payload, len), now);
  } else if (mood_topic == topic) {
    face::Mood mood;
    float intensity;
    face::parse_mood((const char*)payload, len, &mood, &intensity);
    the_face.on_mood(mood, intensity, now);
  } else if (level_topic == topic) {
    char buf[8] = {0};
    memcpy(buf, payload, len < 7 ? len : 7);
    int v = atoi(buf);
    the_face.on_level((uint8_t)constrain(v, 0, 255), now);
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
    Serial.println("mqtt conectado");
  } else {
    Serial.printf("mqtt falhou (%d)\n", mqtt.state());
  }
}

}  // namespace

void setup() {
  Serial.begin(115200);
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
  client_id = "valentina-face-" + String((uint32_t)ESP.getEfuseMac(), HEX);

  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);  // com sleep o `level` chega em rajadas
  mqtt.setServer(FACE_MQTT_HOST, FACE_MQTT_PORT);
  mqtt.setCallback(on_message);
  mqtt.setKeepAlive(15);

  the_face.begin(millis(), esp_random());
}

void loop() {
  static uint32_t last_frame = 0;
  const uint32_t now = millis();
  keep_link(now);
  the_face.on_link(WiFi.status() == WL_CONNECTED && mqtt.connected(), now);

  if (now - last_frame >= kFrameMs) {
    last_frame = now;
    the_face.render(frame, now);
    frame.pushSprite(0, 0);
  }
  delay(1);
}
