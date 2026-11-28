# Placa base v0

Placa de desenvolvimento para o primeiro protótipo, a cabeça e o pescoço na bancada.
Os módulos prontos encaixam em barra de pinos, e cada sensor entra num conector
travado. Se um módulo não servir, troca-se o módulo, não a placa.

A v0 não precisa caber no tronco: é uma placa de bancada de 100 × 70 mm com 4 furos M3.
A v1 integra os componentes e ganha o contorno do tronco (40 × 70 mm, ver
`params.json → parts → carrier`).

## O que ela liga

```mermaid
flowchart LR
  BAT["7,4 V (fonte de bancada ou 2S)"] -->|XT30 + fusível 7,5 A| BUS["Barramento dos servos"]
  BAT --> BUCK["Buck 5 V 3 A"]
  BUCK --> ESP["ESP32-S3-DevKitC-1 N16R8"]
  BUCK --> AMP["MAX98357A"]
  ESP -->|SPI2, CS por tela| OLHOS["2 × GC9A01"]
  ESP -->|UART1 + DIR| HD["74LVC1G126 / 74LVC1G125"]
  HD --> BUS
  BUS --> S1["STS3215 × 3 (pescoço, acenar, girar)"]
  BUS --> S2["SCS0009 × 3 (roll, antenas)"]
  ESP -->|I2C, Qwiic| SENS["IMU · ToF"]
  ESP -->|I2S0| AMP --> FAL["2 alto-falantes 28 mm"]
  MIC["2 × INMP441"] -->|I2S1| ESP
  ESP --> LED["WS2812 (faixa e estado)"]
  ESP -->|Wi-Fi, MQTT| VAL["Valentina"]
```

## Pinagem

A pinagem fica em [pinos.json](pinos.json). O `gerar_header.py` gera
`firmware/face/include/placa_v0.h` com os mesmos números, então o firmware e a placa
não se desencontram. A tabela evita os GPIO 26 a 37 (flash e PSRAM octal), os de boot
(0, 3, 45, 46) e os da USB (19, 20).

| Grupo | Sinais |
|---|---|
| Olhos | SCLK 12, MOSI 11, DC 9, RST 14, BL 13, CS esquerdo 10, CS direito 8 |
| Servos | TX 17, RX 18, DIR 16 |
| Sensores (I2C) | SDA 41, SCL 42 |
| Som | amplificador: BCLK 4, LRCLK 5, DIN 6, SD 7; microfones: SCK 38, WS 39, SD 40 |
| Luz | WS2812 21 |
| Toque | cabeça 1, costas 2 |
| Reserva | 15, 47 |

## Conectores

| Conector | Qtd | Tipo | Liga |
|---|---|---|---|
| Entrada 7,4 V | 1 | XT30 macho | fonte de bancada ou bateria 2S |
| Barramento dos servos | 4 | 3 pinos de 2,5 mm (JST-XH na placa; conferir com o cabo Feetech) | GND, V+, dados; os servos se encadeiam |
| Tela | 2 | 8 pinos 2,54 mm | VCC, GND, SCL, SDA, DC, CS, RST, BL (direto no GPIO 13: o módulo tem transistor próprio) |
| Qwiic | 3 | JST-SH 4 pinos | 3V3, GND, SDA, SCL |
| Microfones | 2 | JST-GH 6 pinos | 3V3, GND, SCK, WS, SD, L/R |
| Amplificador | 1 | barra fêmea de 7 pinos | módulo MAX98357A (LRC, BCLK, DIN, GAIN, SD, GND, VIN); os dois falantes, em paralelo (4 Ω), ligam no borne do módulo |
| Faixa de LED | 1 | JST-PH 3 pinos | 5 V, GND, dados (com resistor de 330 Ω) |
| Toque | 2 | 1 pino | eletrodo de cobre colado por dentro da carcaça |

## Energia

| Consumidor | Típico | Pico |
|---|---|---|
| 3 × STS3215 (7,4 V) | 0,3 A | ~6 A travados |
| 3 × SCS0009 | 0,1 A | ~1,5 A |
| ESP32-S3 com Wi-Fi | 0,15 A | 0,35 A |
| 2 × GC9A01 com luz de fundo | 0,08 A | 0,1 A |
| MAX98357A falando | 0,2 A | 0,6 A |

Os servos puxam direto dos 7,4 V, atrás de um fusível de 7,5 A. Um buck de 5 V e 3 A
alimenta o resto. A medição de corrente fica para a v1, com um shunt de 10 mΩ: os
módulos INA219 prontos medem só até ~3 A, e os servos da cabeça passam de 6 A travados.

## Lista de peças da placa

| Peça | Qtd | Observação |
|---|---|---|
| PCB 100 × 70 mm, 2 camadas | 1 | 5 unidades saem por ~US$ 5 mais frete |
| ESP32-S3-DevKitC-1 N16R8 | 1 | encaixe em 2 barras fêmea |
| Módulo buck 5 V 3 A (MINI560 ou MP1584) | 1 | encaixe em barra |
| 74LVC1G126 + 74LVC1G125 (SOT-23-5) | 1 + 1 | meio-duplex dos servos, alimentados em 3,3 V |
| Porta-fusível de lâmina + fusível 7,5 A | 1 | |
| XT30, JST-XH, JST-SH, JST-GH, JST-PH | conforme tabela | |
| Resistores e capacitores 0805 | 7 | pull-ups do I2C e do barramento, desacoplamento, 330 Ω do LED |

## Placa no KiCad

```bash
"/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3" pcb/v0/gerar_pcb.py
```

Gera `remige_v0.kicad_pcb` a partir do `pinos.json`: 33 componentes, 31 redes,
contorno de 100 × 70 mm, 4 furos M3 e plano de terra nas duas faces. O DRC do KiCad
passa sem sobreposição nem curto. Sobram dois avisos de serigrafia no XT30, que fica de
propósito na borda.

![Placa v0 com os componentes posicionados](../../renders/pcb_v0.png)

## O que falta

- **Trilhas.** As ligações estão definidas (ratsnest), mas ainda não roteadas: são
  98 ligações. Dá para rotear à mão no KiCad ou com o Freerouting, um autorroteador
  aberto que precisa de Java. Depois disso saem os Gerbers para a fábrica.
- **Conferir na mão:** a distância entre as barras do ESP32-S3-DevKitC-1 (22,86 mm) e a
  ordem dos pinos dele, a ordem dos fios do cabo Feetech (GND, V+, dados) e o nível do
  dado dos servos (3,3 V). Se o servo não aceitar 3,3 V, os dois buffers passam a ser
  alimentados em 5 V.
- **Esquema.** A v0 sai direto da tabela para a placa, sem esquema. Para a v1, com os
  componentes integrados, vale ter o esquema e o ERC.
