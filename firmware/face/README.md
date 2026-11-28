# Cabeça do Rémige (rosto da Valentina)

Firmware do ESP32-S3 da cabeça: desenha os olhos nas telas redondas GC9A01 (240×240)
e move pescoço, cabeça e antenas pelo barramento dos servos Feetech. Um simulador no
Mac roda **o mesmo código de desenho e de pose**. Protocolo MQTT em
[docs/protocolo-rosto.md](../../docs/protocolo-rosto.md).

```
lib/face/          olhos e pose (estado + humor + volume + gestos); sem tela, rede nem servo
lib/servo/         pacotes do barramento Feetech (STS3215 e SCS0009) e a tabela das juntas
src/main_esp32.cpp ESP32-S3: telas por SPI (LovyanGFX), servos na UART1, Wi-Fi e MQTT
src/main_native.cpp Mac: janela SDL com os dois olhos e a pose, libmosquitto, --render
include/face_config.example.h  Wi-Fi, broker, modo das telas e servos (copie para face_config.h)
include/placa_v0.h GERADO de pcb/v0/pinos.json: os pinos da placa base
tests_host/        teste dos pacotes dos servos, compilado direto no Mac
```

Dois modos (`FACE_EYES`):

- **1**: uma tela com os dois olhos e a boca, o rosto de bancada.
- **2**: uma tela redonda por olho, a cabeça do Rémige. As duas telas dividem o SPI, e
  cada uma tem o seu CS. A boca vira a faixa de luz sob o visor.

Com `FACE_SERVOS 1`, a pose vira posição dos servos 50 vezes por segundo:
pescoço, acenar e girar (STS3215, ids 1–3), inclinar e antenas (SCS0009, ids 4–6).
Os centros e o sentido de cada servo ficam em `lib/servo/src/head_joints.h` e saem da
calibração com a cabeça montada.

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

```bash
mosquitto_pub -t valentina/face/mood -r -m '{"mood":"proud","intensity":0.8}'
```

```bash
mosquitto_pub -t valentina/face/gesture -m '{"gesture":"nod"}'
```

```bash
mosquitto_pub -t valentina/face/look -m '{"yaw":25,"pitch":10,"seconds":4}'
```

Para ver tudo passando em loop (conversa, os 9 humores, fala preocupada, erro):

```bash
./demo.sh
```

Para ver todos os estados e humores em imagens (`estados.bmp` e `humores.bmp` no modo
de uma tela; `cabeca.bmp` com os dois olhos e a pose):

```bash
.pio/build/native/program --render /tmp
```

Variáveis do simulador: `FACE_MQTT_HOST`, `FACE_MQTT_PORT`, `FACE_TOPIC`,
`FACE_SIM_SCALE` (1 a 4, padrão 2) e `FACE_SIM_EYES` (1 = uma tela; 2, o padrão = a
cabeça do Rémige).

Teste dos pacotes dos servos, sem placa:

```bash
c++ -std=c++17 -Ilib/servo/src lib/servo/src/servo_bus.cpp tests_host/servo_test.cpp -o /tmp/servo_test && /tmp/servo_test
```

**Tamanho real:** a GC9A01 tem ~3,2 cm de diâmetro. A escala conta pixels físicos: com
`FACE_SIM_SCALE=1`, cada pixel da GC9A01 é um pixel da tela do Mac, e numa tela Retina o
círculo fica com ~2,7 cm, perto do real. O padrão (2) fica com o dobro, ~5,4 cm.

A janela tem tamanho fixo de propósito: redimensionável, o macOS a encaixava como painel
de meia tela.

## Placa

1. `cp include/face_config.example.h include/face_config.h` e preencha Wi-Fi, broker e pinos.
2. `pio run -e esp32s3 -t upload`, depois `pio device monitor` para ver a conexão.

O ambiente assume ESP32-S3 N16R8 (16 MB de flash, 8 MB de PSRAM octal). Para outra
placa, troque `board`, `memory_type` e a partição no `platformio.ini`. Sem PSRAM, o
quadro cai para 8 bits de cor sozinho.

Ainda não testado na placa: pinos, inversão de cor (`FACE_INVERT`), velocidade do SPI,
as duas telas no mesmo SPI, o barramento dos servos (nível de 3,3 V, 1 Mbps) e o Wi-Fi
caindo de verdade. O firmware compila para o ESP32-S3 com os dois modos.
