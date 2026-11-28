"""Converte a política do Mac (stable-baselines3) em pesos para o Brax começar dela.

    uv run --no-project --with mujoco --with gymnasium --with stable-baselines3 \\
        python -I gpu/preparar_pesos.py            # sim/treino/andar/politica.zip -> gpu/pesos_iniciais.npz

A rede é a mesma nos dois lados: 41 -> 256 -> 256 -> 10 com ELU, média sem tanh e o
desvio do ruído como parâmetro separado (log). O crítico (valor) vai junto.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "sim" / "treino" / "andar" / "politica.zip"
OUT = ROOT / "gpu" / "pesos_iniciais.npz"


def main() -> None:
    from stable_baselines3 import PPO

    model = PPO.load(SRC, device="cpu")
    sd = {k: v.cpu().numpy() for k, v in model.policy.state_dict().items()}
    arr = {
        "p_W0": sd["mlp_extractor.policy_net.0.weight"].T, "p_b0": sd["mlp_extractor.policy_net.0.bias"],
        "p_W1": sd["mlp_extractor.policy_net.2.weight"].T, "p_b1": sd["mlp_extractor.policy_net.2.bias"],
        "p_W2": sd["action_net.weight"].T, "p_b2": sd["action_net.bias"],
        "log_std": sd["log_std"],
        "v_W0": sd["mlp_extractor.value_net.0.weight"].T, "v_b0": sd["mlp_extractor.value_net.0.bias"],
        "v_W1": sd["mlp_extractor.value_net.2.weight"].T, "v_b1": sd["mlp_extractor.value_net.2.bias"],
        "v_W2": sd["value_net.weight"].T, "v_b2": sd["value_net.bias"],
    }
    meta = {"origem": SRC.name, "passos_no_mac": int(model.num_timesteps), "ativacao": "elu"}
    np.savez(OUT, meta=json.dumps(meta), **{k: v.astype(np.float32) for k, v in arr.items()})
    print(f"{OUT.relative_to(ROOT)}: {model.num_timesteps:,} passos do Mac")


if __name__ == "__main__":
    main()
