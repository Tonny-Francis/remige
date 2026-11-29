"""Adapta uma política de observação 41 (rodada 1) ao ambiente atual, de 51.

    uv run --no-project --with numpy python gpu/adaptar_pesos.py gpu/saida/rodada3/politica_gpu.npz 304295264

As 10 entradas novas (a penúltima ação) começam com peso zero, então a rede se comporta
exatamente como antes e aprende a usá-las no treino. O segundo argumento é o total de
passos já treinados (Mac + GPU), só para registro. Uma política que já tem 51 entradas
é copiada como está (é assim que uma rodada continua da anterior).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "gpu" / "pesos_iniciais.npz"


def main() -> None:
    z = dict(np.load(sys.argv[1]))
    if z["p_W0"].shape[0] == 41:
        for k in ("p_W0", "v_W0"):
            z[k] = np.concatenate([z[k], np.zeros((10, z[k].shape[1]), np.float32)], axis=0)
    assert z["p_W0"].shape[0] == 51, "formato de observação desconhecido"
    total = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    z.pop("meta", None)
    meta = {"origem": Path(sys.argv[1]).name, "passos_no_mac": total, "ativacao": "elu"}
    np.savez(OUT, meta=json.dumps(meta), **{k: v.astype(np.float32) for k, v in z.items()})
    print(f"{OUT.relative_to(ROOT)}: observação 51, {total:,} passos antes")


main()
