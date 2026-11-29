"""Treino do andar no Mac, para rodar por dias. A GPU depois só refina.

    D=(--no-project --with mujoco --with gymnasium --with stable-baselines3)
    caffeinate -i uv run "${D[@]}" python -I sim/treino/andar_treinar.py treinar      # começa ou continua
    uv run "${D[@]}" python -I sim/treino/andar_treinar.py avaliar [pesos.npz]        # segue o comando?
    uv run "${D[@]}" mjpython -I sim/treino/andar_treinar.py ver [pesos.npz]          # janela 3D ao vivo
    (com um .npz do gpu/saida, mostra a política que veio da GPU)

Roda até você parar (Ctrl+C salva antes de sair). Rodar de novo continua de onde parou.
Saídas em sim/treino/andar/:
  politica.zip          o treino (stable-baselines3), salvo a cada ~1 milhão de passos
  politica_pesos.npz    só a rede da política (camadas e ativação), para o treino na GPU
                        começar dela em vez de começar do zero
  progresso.csv         passos, horas, episódio médio, recompensa, velocidade pedida e feita
  marcos/               uma cópia a cada 50 milhões de passos
"""

from __future__ import annotations

import csv
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from andar import Andar  # noqa: E402

OUT = HERE / "andar_v2"  # v2: observação de 51 e atraso nos comandos (a pasta andar é a v1)
POLICY = OUT / "politica.zip"
SAVE_EVERY = 1_000_000
MILESTONE = 50_000_000
NET = [256, 256]


def export_weights(model, path: Path) -> None:
    """Rede da política em formato neutro: camadas (W, b) da entrada até a ação e o desvio do ruído."""
    sd = model.policy.state_dict()
    arrays, meta = {}, {"ativacao": "elu", "camadas": [], "obs": 51, "acao": 10}
    i = 0
    for k in sorted(k for k in sd if k.startswith("mlp_extractor.policy_net") and k.endswith("weight")):
        arrays[f"W{i}"] = sd[k].cpu().numpy()
        arrays[f"b{i}"] = sd[k.replace("weight", "bias")].cpu().numpy()
        meta["camadas"].append(list(arrays[f"W{i}"].shape))
        i += 1
    arrays[f"W{i}"] = sd["action_net.weight"].cpu().numpy()
    arrays[f"b{i}"] = sd["action_net.bias"].cpu().numpy()
    meta["camadas"].append(list(arrays[f"W{i}"].shape))
    arrays["log_std"] = sd["log_std"].cpu().numpy()
    tmp = path.with_name("pesos_tmp.npz")
    np.savez(tmp, meta=json.dumps(meta), **arrays)
    tmp.replace(path)


def atomic_save(model) -> None:
    tmp = OUT / "politica_tmp.zip"
    model.save(tmp)
    tmp.replace(POLICY)
    export_weights(model, OUT / "politica_pesos.npz")


def train() -> None:
    import torch
    from stable_baselines3 import PPO
    from stable_baselines3.common.vec_env import SubprocVecEnv, VecMonitor

    OUT.mkdir(exist_ok=True)
    (OUT / "marcos").mkdir(exist_ok=True)
    env = VecMonitor(SubprocVecEnv([lambda i=i: Andar(seed=1000 + i) for i in range(8)]),
                     info_keywords=("fwd_med", "cmd_med"))
    if POLICY.exists():
        model = PPO.load(POLICY, env=env, device="cpu")
        print(f"continuando de {model.num_timesteps:,} passos", flush=True)
    else:
        model = PPO("MlpPolicy", env, n_steps=1024, batch_size=4096, n_epochs=5, learning_rate=3e-4, gamma=0.99,
                    gae_lambda=0.95, ent_coef=0.0, clip_range=0.2, max_grad_norm=1.0,
                    policy_kwargs={"net_arch": {"pi": NET, "vf": NET}, "activation_fn": torch.nn.ELU,
                                   "log_std_init": -0.7},
                    verbose=0, seed=0, device="cpu")
    log = OUT / "progresso.csv"
    new = not log.exists()
    t0, start = time.time(), model.num_timesteps
    hours0 = 0.0
    if not new:
        rows = list(csv.DictReader(log.open()))
        hours0 = float(rows[-1]["horas"]) if rows else 0.0
    with log.open("a", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["passos", "horas", "episodio_s", "recompensa", "pedido_cm_s", "feito_cm_s"])
        try:
            while True:
                model.learn(total_timesteps=SAVE_EVERY, reset_num_timesteps=False)
                n = model.num_timesteps
                buf = list(model.ep_info_buffer)
                ep = np.mean([e["l"] for e in buf]) / 50 if buf else 0
                rew = np.mean([e["r"] for e in buf]) if buf else 0
                ped = np.mean([e.get("cmd_med", 0) for e in buf]) * 100 if buf else 0
                feito = np.mean([e.get("fwd_med", 0) for e in buf]) * 100 if buf else 0
                hours = hours0 + (time.time() - t0) / 3600
                w.writerow([n, f"{hours:.2f}", f"{ep:.1f}", f"{rew:.0f}", f"{ped:.1f}", f"{feito:.1f}"])
                fh.flush()
                atomic_save(model)
                speed = (n - start) / (time.time() - t0)
                print(f"{n:>12,} passos  {hours:6.2f} h  {speed:5.0f}/s  episódio {ep:4.1f} s  "
                      f"recompensa {rew:6.0f}  pedido {ped:4.1f} cm/s  feito {feito:4.1f} cm/s", flush=True)
                if n // MILESTONE != (n - SAVE_EVERY) // MILESTONE:
                    shutil.copy(POLICY, OUT / "marcos" / f"politica_{n // 1_000_000:05d}M.zip")
        except KeyboardInterrupt:
            atomic_save(model)
            print("parado e salvo; rode de novo para continuar", flush=True)
    try:
        env.close()
    except (BrokenPipeError, EOFError):  # no Ctrl+C os processos filhos já saíram
        pass


class PesosNumpy:
    """Política salva como pesos (.npz do gpu/): mesma rede, só numpy. Mesma interface do SB3."""

    def __init__(self, path: Path):
        z = np.load(path)
        self.L = [(z[f"p_W{i}"], z[f"p_b{i}"]) for i in range(3)]

    def predict(self, obs, deterministic=True):
        h = np.asarray(obs, dtype=np.float32)
        for i, (W, b) in enumerate(self.L):
            h = h @ W + b
            if i < 2:
                h = np.where(h > 0, h, np.expm1(h))  # ELU
        return np.clip(h, -1, 1), None


def load_policy(path: Path | None = None):
    from stable_baselines3 import PPO

    path = path or POLICY
    return PesosNumpy(path) if path.suffix == ".npz" else PPO.load(path, device="cpu")


def evaluate(path: Path | None = None) -> None:
    pol = load_policy(path)
    out = []
    for fwd, yaw in ((0.0, 0.0), (0.05, 0.0), (0.10, 0.0), (0.15, 0.0), (0.08, 0.4)):
        env = Andar(seed=7, randomize=False)
        env.fixed_cmd = np.array([fwd, 0.0, yaw])
        falls, vs, ws = 0, [], []
        for k in range(5):
            obs, _ = env.reset(seed=100 + k)
            done = trunc = False
            while not (done or trunc):
                obs, _, done, trunc, info = env.step(pol.predict(obs, deterministic=True)[0])
                if env.t > 2:
                    vs.append(info["fwd"])
                    ws.append(info["wz"])
            falls += int(done)
        row = {"pedido_cm_s": fwd * 100, "feito_cm_s": round(float(np.mean(vs)) * 100, 1),
               "giro_pedido": yaw, "giro_feito": round(float(np.mean(ws)), 2), "quedas": f"{falls}/5"}
        out.append(row)
        print(json.dumps(row, ensure_ascii=False))
    (OUT / "avaliacao.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")


def watch(path: Path | None = None) -> None:
    """Janela 3D: anda, para, vira, troca de comando a cada 5 s; recarrega a política nova."""
    import mujoco.viewer

    src = path or POLICY

    env = Andar(seed=3, randomize=False)
    plan = [(0.10, 0.0), (0.0, 0.0), (0.12, 0.0), (0.08, 0.4), (0.08, -0.4), (0.15, 0.0)]
    stamp, pol = None, None
    with mujoco.viewer.launch_passive(env.m, env.d) as v:
        v.cam.distance, v.cam.elevation = 1.3, -15
        k = 0
        while v.is_running():
            if src.exists() and src.stat().st_mtime != stamp:
                try:
                    pol = load_policy(src)
                    stamp = src.stat().st_mtime
                    print(f"política nova ({getattr(pol, 'num_timesteps', 'pesos da GPU')})", flush=True)
                except Exception:
                    pass
            env.fixed_cmd = np.array([plan[k % len(plan)][0], 0.0, plan[k % len(plan)][1]])
            obs, _ = env.reset(seed=k)
            k += 1
            done = trunc = False
            print(f"comando: {env.cmd[0] * 100:.0f} cm/s, giro {env.cmd[2]:+.1f}", flush=True)
            while not (done or trunc) and v.is_running():
                t0 = time.time()
                a = np.zeros(10) if pol is None else pol.predict(obs, deterministic=True)[0]
                obs, _, done, trunc, _ = env.step(a)
                if env.t >= 5.0:
                    trunc = True
                v.cam.lookat[:] = [env.d.xpos[env.torso][0], env.d.xpos[env.torso][1], 0.2]
                v.sync()
                time.sleep(max(0.0, 0.02 - (time.time() - t0)))
            print("  caiu" if done else "  ok", flush=True)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "treinar"
    path = Path(sys.argv[2]) if len(sys.argv) > 2 else None  # ex.: gpu/saida/politica_gpu.npz
    if cmd == "treinar":
        train()
    else:
        {"avaliar": evaluate, "ver": watch}[cmd](path)
