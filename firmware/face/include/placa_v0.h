// GERADO por pcb/v0/gerar_header.py a partir de pcb/v0/pinos.json. Não edite à mão.
// ESP32-S3-DevKitC-1 N16R8 (encaixe em barra de pinos)
#pragma once

// olhos
#define PLACA_TELA_SCLK 12  // SPI2, compartilhado pelas duas telas
#define PLACA_TELA_MOSI 11
#define PLACA_TELA_DC 9
#define PLACA_TELA_RST 14  // reset das duas telas juntas
#define PLACA_TELA_BL 13  // luz de fundo das duas telas, direto (o módulo tem transistor)
#define PLACA_TELA_CS_ESQ 10
#define PLACA_TELA_CS_DIR 8
// servos
#define PLACA_SERVO_TX 17  // UART1, barramento meio-duplex dos STS3215 e SCS0009
#define PLACA_SERVO_RX 18
#define PLACA_SERVO_DIR 16  // alto = transmite (liga o 74LVC1G126, desliga o 74LVC1G125)
// sensores
#define PLACA_I2C_SDA 41  // Qwiic: IMU e ToF
#define PLACA_I2C_SCL 42
// som
#define PLACA_AMP_BCLK 4  // I2S0 para o MAX98357A
#define PLACA_AMP_LRCLK 5
#define PLACA_AMP_DIN 6
#define PLACA_AMP_SD 7  // desliga o amplificador quando não fala
#define PLACA_MIC_SCK 38  // I2S1, os dois INMP441 (L/R no mesmo barramento)
#define PLACA_MIC_WS 39
#define PLACA_MIC_SD 40
// luz
#define PLACA_LED_FAIXA 21  // WS2812 sob o visor e LED de estado
// toque
#define PLACA_TOQUE_CABECA 1  // TOUCH1
#define PLACA_TOQUE_COSTAS 2  // TOUCH2
// reserva
#define PLACA_LIVRE_1 15
#define PLACA_LIVRE_2 47
