"""Gera a placa base v0 no KiCad (pcb/v0/remige_v0.kicad_pcb) a partir de pinos.json.

    "/Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3" pcb/v0/gerar_pcb.py

Usa o Python do KiCad (módulo pcbnew). Coloca os componentes, liga as redes (ratsnest),
desenha o contorno de 100 × 70 mm com 4 furos M3 e grava a placa. As trilhas ficam por
fazer: no KiCad, roteie à mão ou com um autorroteador. As redes saem da mesma tabela que
gera o header do firmware, então placa e firmware não se desencontram.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pcbnew

HERE = Path(__file__).resolve().parent
PINS = {s["sinal"]: s["gpio"] for s in json.loads((HERE / "pinos.json").read_text())["sinais"]}
LIBS = Path("/Applications/KiCad/KiCad.app/Contents/SharedSupport/footprints")
W, H = 100.0, 70.0

board = pcbnew.BOARD()
nets: dict[str, pcbnew.NETINFO_ITEM] = {}


def net(name: str) -> pcbnew.NETINFO_ITEM:
    if name not in nets:
        n = pcbnew.NETINFO_ITEM(board, name)
        board.Add(n)
        nets[name] = n
    return nets[name]


def place(lib: str, name: str, ref: str, value: str, x: float, y: float, rot: float = 0,
          pads: dict[str, str] | None = None) -> pcbnew.FOOTPRINT:
    fp = pcbnew.FootprintLoad(str(LIBS / f"{lib}.pretty"), name)
    if fp is None:
        sys.exit(f"footprint não achado: {lib}:{name}")
    fp.SetReference(ref)
    fp.SetValue(value)
    fp.SetPosition(pcbnew.VECTOR2I_MM(x, y))
    fp.SetOrientationDegrees(rot)
    board.Add(fp)
    found = set()
    for pad in fp.Pads():  # o mesmo número pode ter mais de um pad (porta-fusível, por exemplo)
        n = (pads or {}).get(pad.GetNumber())
        if n:
            pad.SetNet(net(n))
            found.add(pad.GetNumber())
    missing = set(pads or {}) - found
    if missing:
        sys.exit(f"{ref}: sem os pads {sorted(missing)}")
    return fp


def gpio(sig: str) -> str:
    return f"GPIO{PINS[sig]}_{sig}"


# --- ESP32-S3-DevKitC-1: duas barras fêmea de 22 pinos, 22,86 mm entre si (conferir) ---
J1_PINS = ["+3V3", "+3V3", "EN", "IO4", "IO5", "IO6", "IO7", "IO15", "IO16", "IO17", "IO18",
           "IO8", "IO3", "IO46", "IO9", "IO10", "IO11", "IO12", "IO13", "IO14", "+5V", "GND"]
J3_PINS = ["GND", "TX", "RX", "IO1", "IO2", "IO42", "IO41", "IO40", "IO39", "IO38", "IO37",
           "IO36", "IO35", "IO0", "IO45", "IO48", "IO47", "IO21", "IO20", "IO19", "GND", "GND"]
by_gpio = {g: s for s, g in PINS.items()}


def devkit_net(label: str) -> str | None:
    if label in ("+3V3", "+5V", "GND"):
        return label
    if label.startswith("IO") and int(label[2:]) in by_gpio:
        return gpio(by_gpio[int(label[2:])])
    return None


dk_x, dk_y = 24.0, 22.0
for ref, labels, y in (("J1", J1_PINS, dk_y), ("J3", J3_PINS, dk_y + 22.86)):
    pads = {str(i + 1): n for i, lb in enumerate(labels) if (n := devkit_net(lb))}
    place("Connector_PinSocket_2.54mm", "PinSocket_1x22_P2.54mm_Vertical", ref, "ESP32-S3-DevKitC-1",
          dk_x, y, 90, pads)

# --- energia: XT30, fusível, buck 5 V ---
place("Connector_AMASS", "AMASS_XT30PW-M_1x02_P2.50mm_Horizontal", "J2", "XT30 7,4 V", 6, 15, 90,
      {"1": "VIN", "2": "GND"})
place("Fuse", "Fuseholder_Blade_Mini_Keystone_3568", "F1", "7,5 A", 22, 8, 0, {"1": "VIN", "2": "VBAT"})
place("Connector_PinSocket_2.54mm", "PinSocket_1x04_P2.54mm_Vertical", "J4", "Buck 5 V (IN+ IN- OUT+ OUT-)",
      8, 30, 0, {"1": "VBAT", "2": "GND", "3": "+5V", "4": "GND"})

# --- barramento dos servos: 74LVC1G126 (transmite) e 74LVC1G125 (ouve) ---
# SOT-23-5: 1 OE, 2 A, 3 GND, 4 Y, 5 VCC
place("Package_TO_SOT_SMD", "SOT-23-5", "U1", "74LVC1G126", 30, 58, 0,
      {"1": gpio("SERVO_DIR"), "2": gpio("SERVO_TX"), "3": "GND", "4": "SERVO_DATA", "5": "+3V3"})
place("Package_TO_SOT_SMD", "SOT-23-5", "U2", "74LVC1G125", 40, 58, 0,
      {"1": gpio("SERVO_DIR"), "2": "SERVO_DATA", "3": "GND", "4": gpio("SERVO_RX"), "5": "+3V3"})
place("Capacitor_SMD", "C_0805_2012Metric", "C1", "100n", 30, 53, 0, {"1": "+3V3", "2": "GND"})
place("Capacitor_SMD", "C_0805_2012Metric", "C2", "100n", 40, 53, 0, {"1": "+3V3", "2": "GND"})
place("Resistor_SMD", "R_0805_2012Metric", "R1", "10k", 35, 53, 0, {"1": "SERVO_DATA", "2": "+3V3"})
for i in range(4):  # GND, V+, dados (ordem do cabo Feetech: conferir)
    place("Connector_JST", "JST_XH_B3B-XH-A_1x03_P2.50mm_Vertical", f"J{10 + i}", "Servo", 10.5 + i * 11, 64, 0,
          {"1": "GND", "2": "VBAT", "3": "SERVO_DATA"})

# --- telas (8 pinos: VCC GND SCL SDA DC CS RST BL) ---
for i, (ref, cs) in enumerate((("J5", "TELA_CS_ESQ"), ("J6", "TELA_CS_DIR"))):
    place("Connector_PinHeader_2.54mm", "PinHeader_1x08_P2.54mm_Vertical", ref, "GC9A01", 46 + i * 23, 5, 90,
          {"1": "+3V3", "2": "GND", "3": gpio("TELA_SCLK"), "4": gpio("TELA_MOSI"), "5": gpio("TELA_DC"),
           "6": gpio(cs), "7": gpio("TELA_RST"), "8": gpio("TELA_BL")})

# --- I2C: 3 Qwiic (GND 3V3 SDA SCL) e pull-ups ---
for i in range(3):
    place("Connector_JST", "JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal", f"J{20 + i}", "Qwiic",
          94, 13 + i * 8, 270, {"1": "GND", "2": "+3V3", "3": gpio("I2C_SDA"), "4": gpio("I2C_SCL")})
place("Resistor_SMD", "R_0805_2012Metric", "R2", "4k7", 86, 14, 90, {"1": gpio("I2C_SDA"), "2": "+3V3"})
place("Resistor_SMD", "R_0805_2012Metric", "R3", "4k7", 86, 19, 90, {"1": gpio("I2C_SCL"), "2": "+3V3"})

# --- som: módulo MAX98357A (LRC BCLK DIN GAIN SD GND VIN) e 2 microfones INMP441 ---
place("Connector_PinSocket_2.54mm", "PinSocket_1x07_P2.54mm_Vertical", "J7", "MAX98357A", 70, 64, 90,
      {"1": gpio("AMP_LRCLK"), "2": gpio("AMP_BCLK"), "3": gpio("AMP_DIN"), "5": gpio("AMP_SD"),
       "6": "GND", "7": "+5V"})
for i, lr in enumerate(("GND", "+3V3")):  # L/R: um em cada canal
    place("Connector_JST", "JST_GH_SM06B-GHS-TB_1x06-1MP_P1.25mm_Horizontal", f"J{8 + i}", "INMP441",
          94, 39.5 + i * 13, 270, {"1": "+3V3", "2": "GND", "3": gpio("MIC_SCK"), "4": gpio("MIC_WS"),
                                 "5": gpio("MIC_SD"), "6": lr})

# --- luz e toque ---
place("Resistor_SMD", "R_0805_2012Metric", "R4", "330", 60, 58, 0, {"1": gpio("LED_FAIXA"), "2": "LED_DIN"})
place("Connector_JST", "JST_PH_B3B-PH-K_1x03_P2.00mm_Vertical", "J15", "WS2812", 58, 64, 0,
      {"1": "+5V", "2": "GND", "3": "LED_DIN"})
for i, sig in enumerate(("TOQUE_CABECA", "TOQUE_COSTAS")):
    place("Connector_PinHeader_2.54mm", "PinHeader_1x01_P2.54mm_Vertical", f"J{16 + i}", sig.lower(),
          80, 31 + i * 5, 0, {"1": gpio(sig)})

# --- reserva ---
place("Connector_PinHeader_2.54mm", "PinHeader_1x03_P2.54mm_Vertical", "J18", "reserva", 86, 36, 0,
      {"1": gpio("LIVRE_1"), "2": gpio("LIVRE_2"), "3": "GND"})

# --- contorno e furos ---
def edge(x0, y0, x1, y1):
    s = pcbnew.PCB_SHAPE(board)
    s.SetShape(pcbnew.SHAPE_T_SEGMENT)
    s.SetStart(pcbnew.VECTOR2I_MM(x0, y0))
    s.SetEnd(pcbnew.VECTOR2I_MM(x1, y1))
    s.SetLayer(pcbnew.Edge_Cuts)
    s.SetWidth(pcbnew.FromMM(0.1))
    board.Add(s)


edge(0, 0, W, 0); edge(W, 0, W, H); edge(W, H, 0, H); edge(0, H, 0, 0)
for i, (x, y) in enumerate(((3.5, 3.5), (W - 3.5, 3.5), (3.5, H - 3.5), (W - 3.5, H - 3.5))):
    place("MountingHole", "MountingHole_3.2mm_M3", f"H{i + 1}", "M3", x, y)

# --- plano de terra nas duas faces ---
for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
    z = pcbnew.ZONE(board)
    z.SetLayer(layer)
    z.SetNet(net("GND"))
    outline = z.Outline()
    outline.NewOutline()
    for x, y in ((0.5, 0.5), (W - 0.5, 0.5), (W - 0.5, H - 0.5), (0.5, H - 0.5)):
        outline.Append(pcbnew.FromMM(x), pcbnew.FromMM(y))
    board.Add(z)

out = HERE / "remige_v0.kicad_pcb"
board.Save(str(out))
print(f"{out.name}: {len(board.GetFootprints())} componentes, {len(nets)} redes")
