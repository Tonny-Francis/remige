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

// --- Placa ---
// Pinos da placa base v0 (gerados de pcb/v0/pinos.json). Para fios soltos num
// DevKit, ligue igual à tabela de lá ou troque os FACE_PIN_* abaixo.
#include "placa_v0.h"

// 1 = uma tela com os dois olhos e a boca (o rosto de bancada da Valentina);
// 2 = uma tela redonda por olho (a cabeça do Rémige). A boca vira a faixa de luz.
#define FACE_EYES 2
// 1 = mexe pescoço, cabeça e antenas pelo barramento dos servos (ids em lib/servo/src/head_joints.h).
#define FACE_SERVOS 1
#define FACE_SERVO_BAUD 1000000

// --- Tela GC9A01 (SPI) ---
// Evite GPIO 26-37 nas placas com PSRAM octal.
#define FACE_PIN_SCLK PLACA_TELA_SCLK
#define FACE_PIN_MOSI PLACA_TELA_MOSI
#define FACE_PIN_DC PLACA_TELA_DC
#define FACE_PIN_RST PLACA_TELA_RST
#define FACE_PIN_BL PLACA_TELA_BL       // -1 se a luz de fundo estiver ligada direto no 3V3
#define FACE_PIN_CS PLACA_TELA_CS_ESQ   // com FACE_EYES 1, a única tela
#define FACE_PIN_CS2 PLACA_TELA_CS_DIR  // com FACE_EYES 2, o olho direito
#define FACE_SPI_HZ 40000000    // suba para 80 MHz se a placa aguentar
#define FACE_INVERT true        // a maioria dos GC9A01 precisa de inversão de cor
#define FACE_BRIGHTNESS 200     // 0..255
