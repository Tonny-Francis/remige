"""Adapta uma política de observação 41 (rodada 1) ao ambiente atual, de 51.

    uv run --no-project --with numpy python gpu/adaptar_pesos.py gpu/saida/rodada3/politica_gpu.npz 304295264

As 10 entradas novas (a penúltima ação) começam com peso zero, então a rede se comporta
exatamente como antes e aprende a usá-las no treino. O segundo argumento é o total de
passos já treinados (Mac + GPU), só para registro. Uma política que já tem 51 entradas
é copiada como está (é assim que uma rodada continua da anterior).

Se a política foi treinada com outra escala de ação (sim/acao.py), a última camada é
convertida para que ela faça exatamente os mesmos movimentos na escala nova. Pesos sem
"escala_acao" no meta são da escala usada até a rodada 5.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))
import acao  # noqa: E402

OUT = ROOT / "gpu" / "pesos_iniciais.npz"


def main() -> None:
    z = dict(np.load(sys.argv[1]))
    meta0 = json.loads(str(z["meta"])) if "meta" in z else {}
    antiga = np.array(meta0.get("escala_acao", acao.vetor(acao.SCALE_ATE_RODADA5)), np.float32)
    nova = np.array(acao.vetor(acao.SCALE), np.float32)
    if not np.allclose(antiga, nova):
        k = antiga / nova  # ação nova = ação antiga × k dá o mesmo ângulo
        z["p_W2"], z["p_b2"] = z["p_W2"] * k, z["p_b2"] * k
        z["log_std"] = z["log_std"] + np.log(k)
        print("escala da ação convertida:", dict(zip(acao.LEGS[:5], np.round(k[:5], 2))))
    if z["p_W0"].shape[0] == 41:
        for k in ("p_W0", "v_W0"):
            z[k] = np.concatenate([z[k], np.zeros((10, z[k].shape[1]), np.float32)], axis=0)
    assert z["p_W0"].shape[0] == 51, "formato de observação desconhecido"
    total = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    z.pop("meta", None)
    meta = {"origem": Path(sys.argv[1]).name, "passos_no_mac": total, "ativacao": "elu",
            "escala_acao": [float(x) for x in nova]}
    np.savez(OUT, meta=json.dumps(meta), **{k: v.astype(np.float32) for k, v in z.items()})
    print(f"{OUT.relative_to(ROOT)}: observação 51, {total:,} passos antes")


main()
