"""Refino do andar na GPU (MJX + PPO do Brax), começando dos pesos do Mac.

    python gpu/treinar_gpu.py --minutos 30                     # na EC2, com a GPU
    python gpu/treinar_gpu.py --teste                          # no Mac (CPU), só para ver se roda

Salva em gpu/saida/ a cada avaliação (o tempo pode acabar a qualquer hora):
  politica_gpu.npz    pesos no mesmo formato do pesos_iniciais.npz (o Mac lê e mostra)
  progresso.csv       passos, minutos, recompensa, episódio, velocidade pedida e feita
"""

from __future__ import annotations

import argparse
import csv
import functools
import json
import sys
import time
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from andar_mjx import AndarMJX, randomization_fn  # noqa: E402
from gravar import Gravador  # noqa: E402

OUT = HERE / "saida"


class TempoAcabou(Exception):
    pass
NET = (256, 256)


def to_brax(z) -> tuple[dict, dict]:
    pol = {"params": {
        "MLP_0": {"hidden_0": {"kernel": z["p_W0"], "bias": z["p_b0"]},
                  "hidden_1": {"kernel": z["p_W1"], "bias": z["p_b1"]}},
        "Dense_0": {"kernel": z["p_W2"], "bias": z["p_b2"]},
        "std_logparam": {"log_value": z["log_std"]},
    }}
    val = {"params": {
        "hidden_0": {"kernel": z["v_W0"], "bias": z["v_b0"]},
        "hidden_1": {"kernel": z["v_W1"], "bias": z["v_b1"]},
        "hidden_2": {"kernel": z["v_W2"], "bias": z["v_b2"]},
    }}
    return jax.tree_util.tree_map(jnp.asarray, pol), jax.tree_util.tree_map(jnp.asarray, val)


def from_brax(policy, value) -> dict:
    p, v = policy["params"], value["params"]
    return {
        "p_W0": p["MLP_0"]["hidden_0"]["kernel"], "p_b0": p["MLP_0"]["hidden_0"]["bias"],
        "p_W1": p["MLP_0"]["hidden_1"]["kernel"], "p_b1": p["MLP_0"]["hidden_1"]["bias"],
        "p_W2": p["Dense_0"]["kernel"], "p_b2": p["Dense_0"]["bias"], "log_std": p["std_logparam"]["log_value"],
        "v_W0": v["hidden_0"]["kernel"], "v_b0": v["hidden_0"]["bias"],
        "v_W1": v["hidden_1"]["kernel"], "v_b1": v["hidden_1"]["bias"],
        "v_W2": v["hidden_2"]["kernel"], "v_b2": v["hidden_2"]["bias"],
    }


def main() -> None:
    import flax.linen as nn
    from brax.training.acme import running_statistics, specs
    from brax.training.agents.ppo import networks as ppo_networks
    from brax.training.agents.ppo import train as ppo

    ap = argparse.ArgumentParser()
    ap.add_argument("--minutos", type=float, default=30)
    ap.add_argument("--passos", type=int, default=200_000_000)
    ap.add_argument("--avaliacoes", type=int, default=101, help="quantas vezes salvar e medir ao longo dos passos")
    ap.add_argument("--envs", type=int, default=4096)
    ap.add_argument("--pesos", default=str(HERE / "pesos_iniciais.npz"))
    ap.add_argument("--teste", action="store_true", help="poucos robôs e passos, para conferir no Mac")
    a = ap.parse_args()
    if a.teste:
        a.envs, a.passos = 16, 60_000

    print("dispositivos:", jax.devices(), flush=True)
    OUT.mkdir(exist_ok=True)
    env = AndarMJX()
    factory = functools.partial(
        ppo_networks.make_ppo_networks, policy_hidden_layer_sizes=NET, value_hidden_layer_sizes=NET,
        activation=nn.elu, distribution_type="normal", noise_std_type="log", init_noise_std=0.5)

    restore = None
    if Path(a.pesos).exists():
        z = np.load(a.pesos)
        meta = json.loads(str(z["meta"]))
        pol, val = to_brax(z)
        norm = running_statistics.init_state(specs.Array((env.observation_size,), jnp.dtype("float32")))
        restore = (norm, pol, val)
        passos_mac = meta.get("passos_no_mac")  # um .npz salvo pela GPU não tem este campo
        origem = f"pesos anteriores ({passos_mac:,} passos)" if passos_mac else f"pesos de {Path(a.pesos).name}"
        print(f"começando dos {origem}", flush=True)
    else:
        print("sem pesos do Mac: começando do zero", flush=True)

    t0 = time.time()
    log = (OUT / "progresso.csv").open("w", newline="")
    w = csv.writer(log)
    w.writerow(["passos", "minutos", "recompensa", "episodio_s", "pedido_cm_s", "feito_cm_s", "quedas_por_passo"])

    def progress(step, metrics):
        mins = (time.time() - t0) / 60
        r = float(metrics.get("eval/episode_reward", np.nan))
        ln = float(metrics.get("eval/avg_episode_length", np.nan)) * env.dt
        ped = float(metrics.get("eval/episode_cmd_fwd", np.nan)) / max(ln / env.dt, 1) * 100
        feito = float(metrics.get("eval/episode_fwd", np.nan)) / max(ln / env.dt, 1) * 100
        q = float(metrics.get("eval/episode_quedas", np.nan))
        w.writerow([step, f"{mins:.1f}", f"{r:.0f}", f"{ln:.1f}", f"{ped:.1f}", f"{feito:.1f}", f"{q:.2f}"])
        log.flush()
        sps = float(metrics.get("training/sps", 0.0))
        print(f"{step:>12,} passos  {mins:5.1f} min  {sps:7.0f}/s  recompensa {r:7.0f}  episódio {ln:4.1f} s  "
              f"pedido {ped:4.1f} cm/s  feito {feito:4.1f} cm/s", flush=True)
        if mins > a.minutos:  # os pesos desta avaliação já foram salvos
            raise TempoAcabou

    gravador = Gravador(OUT)

    def save(step, make_policy, params):
        _norm, policy, value = params[0], params[1], params[2] if len(params) > 2 else None
        if value is None:
            return
        arr = {k: np.asarray(v) for k, v in from_brax(policy, value).items()}
        tmp = OUT / "politica_tmp.npz"
        np.savez(tmp, meta=json.dumps({"origem": "gpu", "minutos": round((time.time() - t0) / 60, 1),
                                       "escala_acao": [float(x) for x in env.scale]}), **arr)
        tmp.replace(OUT / "politica_gpu.npz")
        gravador(step, make_policy, params)  # 16 robôs andando, para a página web

    num_evals = 3 if a.teste else a.avaliacoes
    kw = dict(
        environment=env, num_timesteps=a.passos, num_evals=num_evals, episode_length=1000, action_repeat=1,
        num_envs=a.envs, num_eval_envs=min(a.envs, 128), batch_size=min(256, a.envs), num_minibatches=8 if a.teste else 32,
        unroll_length=20, num_updates_per_batch=4, learning_rate=1e-4, entropy_cost=5e-4, discounting=0.98,
        gae_lambda=0.95, max_grad_norm=1.0, normalize_observations=False, reward_scaling=1.0,
        network_factory=factory, randomization_fn=randomization_fn(env), progress_fn=progress,
        policy_params_fn=save, seed=0, restore_params=restore, restore_value_fn=True, deterministic_eval=True,
    )
    if a.teste:
        kw.update(batch_size=16, num_minibatches=4, unroll_length=10, num_eval_envs=4, episode_length=100)
    try:
        ppo.train(**kw)
    except TempoAcabou:
        print(f"tempo de {a.minutos:.0f} min acabou; parando com a última política salva", flush=True)
    log.close()
    print(f"pronto em {(time.time() - t0) / 60:.1f} min; pesos em {OUT / 'politica_gpu.npz'}", flush=True)


if __name__ == "__main__":
    main()
