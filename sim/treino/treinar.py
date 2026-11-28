"""Treina, avalia e grava o teste de equilíbrio no Mac.

    uv run --no-project --with mujoco --with gymnasium --with stable-baselines3 --with imageio[ffmpeg] \\
        python -I sim/treino/treinar.py base                 # sem aprender: só o controle de posição
    ... python -I sim/treino/treinar.py treinar 3000000      # PPO, N passos (8 robôs em paralelo)
    ... python -I sim/treino/treinar.py avaliar              # base x política, empurrões de 3 a 12 N
    ... python -I sim/treino/treinar.py video                # renders/sim_equilibrio.mp4
    ... mjpython -I sim/treino/treinar.py ver                # janela 3D ao vivo, durante o treino

A política fica em sim/treino/politica.zip; o resultado da avaliação, em sim/treino/resultado.json.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from equilibrio import Equilibrio  # noqa: E402

ROOT = HERE.parents[1]
POLICY = HERE / "politica.zip"


def episodes(policy, push: tuple[float, float], n: int = 30, seed0: int = 1000) -> dict:
    env = Equilibrio(push_n=push)
    times, falls = [], 0
    for k in range(n):
        obs, _ = env.reset(seed=seed0 + k)
        done = trunc = False
        while not (done or trunc):
            a = np.zeros(10) if policy is None else policy.predict(obs, deterministic=True)[0]
            obs, _, done, trunc, _ = env.step(a)
        times.append(env.t)
        falls += int(done)
    return {"empurrao_n": list(push), "quedas": falls, "de": n, "tempo_medio_s": round(float(np.mean(times)), 2)}


def train(steps: int) -> None:
    from stable_baselines3 import PPO
    from stable_baselines3.common.vec_env import SubprocVecEnv, VecMonitor

    env = VecMonitor(SubprocVecEnv([lambda i=i: Equilibrio(seed=i) for i in range(8)]))
    model = PPO("MlpPolicy", env, n_steps=512, batch_size=2048, n_epochs=5, learning_rate=3e-4, gamma=0.98,
                gae_lambda=0.95, ent_coef=0.0, clip_range=0.2, policy_kwargs={"net_arch": [128, 128], "log_std_init": -1.0},
                verbose=0, seed=0, device="cpu")
    t0 = time.time()
    chunk = 250_000
    done = 0
    while done < steps:
        model.learn(total_timesteps=min(chunk, steps - done), reset_num_timesteps=False)
        done = model.num_timesteps
        rew = [e["r"] for e in model.ep_info_buffer] or [0]
        ln = [e["l"] for e in model.ep_info_buffer] or [0]
        el = time.time() - t0
        print(f"{done:>9} passos  {el / 60:5.1f} min  {done / el:6.0f} passos/s  "
              f"episódio médio {np.mean(ln) / 50:4.1f} s  recompensa {np.mean(rew):7.1f}", flush=True)
        tmp = POLICY.with_name("politica_tmp.zip")
        model.save(tmp)
        tmp.replace(POLICY)  # troca de uma vez: quem está assistindo nunca lê pela metade
    env.close()


def evaluate() -> None:
    from stable_baselines3 import PPO

    pol = PPO.load(POLICY, device="cpu")
    out = {}
    for push in ((3.0, 7.0), (7.0, 12.0)):
        key = f"{push[0]:.0f}-{push[1]:.0f}N"
        out[key] = {"sem_aprender": episodes(None, push), "politica": episodes(pol, push)}
        print(key, json.dumps(out[key], ensure_ascii=False))
    (HERE / "resultado.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")


def video() -> None:
    import imageio.v2 as imageio
    from stable_baselines3 import PPO

    pol = PPO.load(POLICY, device="cpu")
    frames = []
    for label, p in (("sem aprender", None), ("politica", pol)):
        env = Equilibrio(push_n=(7.0, 12.0), seed=7)
        obs, _ = env.reset(seed=7)
        done = trunc = False
        while not (done or trunc):
            a = np.zeros(10) if p is None else p.predict(obs, deterministic=True)[0]
            obs, _, done, trunc, _ = env.step(a)
            frames.append(env.render())
        for _ in range(25):  # meio segundo parado no fim
            frames.append(frames[-1])
        print(f"{label}: {env.t:.1f} s {'(caiu)' if done else '(em pé)'}")
    out = ROOT / "renders" / "sim_equilibrio.mp4"
    imageio.mimsave(out, frames, fps=50, codec="libx264", quality=7)
    print(out)


def watch() -> None:
    """Janela 3D ao vivo: a cada episódio recarrega a última política salva pelo treino.

    No macOS a janela do MuJoCo precisa do `mjpython` (vem junto com o pacote mujoco)."""
    import mujoco.viewer
    from stable_baselines3 import PPO

    env = Equilibrio(push_n=(3.0, 9.0))
    stamp, pol, ep = None, None, 0
    with mujoco.viewer.launch_passive(env.m, env.d) as v:
        while v.is_running():
            if POLICY.exists() and POLICY.stat().st_mtime != stamp:
                stamp = POLICY.stat().st_mtime
                try:
                    pol = PPO.load(POLICY, device="cpu")
                except Exception:  # o treino ainda está gravando: fica com a anterior
                    stamp = None
                    continue
                print(f"política nova carregada ({time.strftime('%H:%M:%S')})", flush=True)
            obs, _ = env.reset(seed=ep)
            ep += 1
            done = trunc = False
            while not (done or trunc) and v.is_running():
                t0 = time.time()
                a = np.zeros(10) if pol is None else pol.predict(obs, deterministic=True)[0]
                obs, _, done, trunc, _ = env.step(a)
                v.sync()
                time.sleep(max(0.0, 0.02 - (time.time() - t0)))  # tempo real: 50 Hz
            print(f"episódio {ep}: {env.t:4.1f} s {'caiu' if done else 'em pé até o fim'}", flush=True)


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "base"
    if cmd == "base":
        for push in ((3.0, 7.0), (7.0, 12.0)):
            print(json.dumps(episodes(None, push), ensure_ascii=False))
    elif cmd == "treinar":
        train(int(sys.argv[2]) if len(sys.argv) > 2 else 3_000_000)
    elif cmd == "avaliar":
        evaluate()
    elif cmd == "video":
        video()
    elif cmd == "ver":
        watch()


if __name__ == "__main__":
    main()
