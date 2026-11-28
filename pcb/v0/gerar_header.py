"""Gera firmware/face/include/placa_v0.h a partir de pcb/v0/pinos.json.

    python3 pcb/v0/gerar_header.py
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
d = json.loads((HERE / "pinos.json").read_text())
lines = ["// GERADO por pcb/v0/gerar_header.py a partir de pcb/v0/pinos.json. Não edite à mão.",
         f"// {d['mcu']}", "#pragma once", ""]
group = None
for s in d["sinais"]:
    if s["grupo"] != group:
        group = s["grupo"]
        lines.append(f"// {group}")
    note = f"  // {s['nota']}" if s.get("nota") else ""
    lines.append(f"#define PLACA_{s['sinal']} {s['gpio']}{note}")
out = ROOT / "firmware" / "face" / "include" / "placa_v0.h"
out.write_text("\n".join(lines) + "\n")
gpios = [s["gpio"] for s in d["sinais"]]
assert len(gpios) == len(set(gpios)), "GPIO repetido"
assert not set(gpios) & set(range(26, 38)) | {0, 3, 19, 20, 45, 46} & set(gpios), "GPIO proibido"
print(f"{out.relative_to(ROOT)}: {len(gpios)} sinais")
