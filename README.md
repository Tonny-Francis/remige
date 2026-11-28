# Rosto da Valentina (B-face)

Firmware do TFT redondo GC9A01 (240×240) num ESP32-S3, mais um simulador no Mac
com **o mesmo código de desenho**. Protocolo MQTT em
[docs/22-face-protocol.md](../../docs/22-face-protocol.md).

```
lib/face/          desenho e animação (estado + volume -> olhos e boca); sem tela nem rede
src/main_esp32.cpp ESP32-S3: GC9A01 por SPI (LovyanGFX), Wi-Fi e PubSubClient
src/main_native.cpp Mac: janela SDL 2x, libmosquitto, e --render para gerar imagens
include/face_config.example.h  Wi-Fi, broker e pinos (copie para face_config.h)
```

## Simulador no Mac

Precisa de `brew install sdl2 mosquitto` e do PlatformIO (`uv tool install platformio`).

```bash
/opt/homebrew/opt/mosquitto/sbin/mosquitto -p 1883
```

```bash
pio run -e native && .pio/build/native/program
```

A janela dorme até o broker responder. Para ela reagir à conversa, rode o laço de voz
com `FACE_ENABLED=true MQTT_HOST=localhost valentina voice`, ou publique na mão:

```bash
mosquitto_pub -t valentina/face/state -r -m '{"state":"thinking"}'
```

Para ver todos os estados numa imagem só (`estados.bmp`):

```bash
.pio/build/native/program --render /tmp
```

Variáveis do simulador: `FACE_MQTT_HOST`, `FACE_MQTT_PORT`, `FACE_TOPIC`.

## Placa

1. `cp include/face_config.example.h include/face_config.h` e preencha Wi-Fi, broker e pinos.
2. `pio run -e esp32s3 -t upload`, depois `pio device monitor` para ver a conexão.

O ambiente assume ESP32-S3 N16R8 (16 MB de flash, 8 MB de PSRAM octal). Para outra
placa, troque `board`, `memory_type` e a partição no `platformio.ini`. Sem PSRAM, o
quadro cai para 8 bits de cor sozinho.

Ainda não testado na placa: pinos, inversão de cor (`FACE_INVERT`), velocidade do SPI
e o Wi-Fi caindo de verdade.
