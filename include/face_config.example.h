// Copie para include/face_config.h (fica fora do git) e ajuste.
// Sem face_config.h, o firmware compila com estes valores, que não conectam em nada.
#pragma once

// --- Rede ---
#define FACE_WIFI_SSID "minha-rede"
#define FACE_WIFI_PASS "senha"
#define FACE_MQTT_HOST "192.168.0.10"  // o broker do Tasmota (ADR-0014)
#define FACE_MQTT_PORT 1883
#define FACE_MQTT_USER ""              // vazio = sem autenticação
#define FACE_MQTT_PASS ""
#define FACE_TOPIC "valentina/face"

// --- Tela GC9A01 (SPI) ---
// Padrão para ESP32-S3 DevKitC com fios; evite GPIO 26-37 nas placas com PSRAM
// octal. Placas com a tela integrada têm pinos fixos: copie do esquema delas.
#define FACE_PIN_SCLK 12
#define FACE_PIN_MOSI 11
#define FACE_PIN_CS 10
#define FACE_PIN_DC 9
#define FACE_PIN_RST 14
#define FACE_PIN_BL 13          // -1 se a luz de fundo estiver ligada direto no 3V3
#define FACE_SPI_HZ 40000000    // suba para 80 MHz se a placa aguentar
#define FACE_INVERT true        // a maioria dos GC9A01 precisa de inversão de cor
#define FACE_BRIGHTNESS 200     // 0..255
