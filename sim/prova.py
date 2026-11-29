"""A prova dos portões (docs/prontidao.md): a mesma para toda política, separada do treino.

    D="--no-project --with mujoco --with gymnasium --with stable-baselines3"
    uv run $D python -I sim/prova.py gpu/saida/rodada3/politica_gpu.npz            # portões 1 e 2
    uv run $D python -I sim/prova.py politica.npz --leve                          # na física da GPU
    uv run $D python -I sim/prova.py politica.npz --n 10                          # rápida

Física precisa do Mac (passo de 2 ms), que é o portão 3 para uma política treinada na GPU.
Cada tentativa dura 20 s com um comando fixo. Grava o resultado em sim/provas/<nome>.json.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import mujoco
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "treino"))
import andar  # noqa: E402
from andar_treinar import load_policy  # noqa: E402

# (frente em m/s, giro em rad/s)
COMANDOS = [(0.0, 0.0), (0.05, 0.0), (0.10, 0.0), (0.15, 0.0), (0.08, 0.4), (0.08, -0.4)]
TORQUE_MAX = 1.9       # N·m, STS3215 a 7,4 V (catálogo, a medir)
VEL_MAX = 4.7          # rad/s, STS3215 sem carga (catálogo, a medir)

_env = _pol = None


def _init(path: str, leve: bool) -> None:
    global _env, _pol
    if leve:
        andar.SUBSTEPS = 5
    _env = andar.Andar(seed=0, randomize=False)
    if leve:
        _env.m.opt.timestep, _env.m.opt.iterations, _env.m.opt.ls_iterations = 0.004, 4, 8
    _env.nominal = {k: getattr(_env.m, k).copy() for k in
                    ("geom_friction", "body_mass", "actuator_gainprm", "actuator_biasprm", "actuator_forcerange")}
    _pol = load_policy(Path(path))


# cada condição do portão 2, para medir também uma de cada vez
FATORES = ("atrito", "massa", "forca", "atraso", "imu", "juntas", "empurrao")


def episodio(args: tuple[int, int, tuple]) -> dict:
    seed, c, estresse = args
    env, pol, rng = _env, _pol, np.random.default_rng(seed)
    m = env.m
    for k, v in env.nominal.items():
        getattr(m, k)[:] = v
    atraso, vies = 0, np.zeros(6)
    if "atrito" in estresse:
        feet = list(env.feet.values())
        m.geom_friction[feet, 0] = env.nominal["geom_friction"][feet, 0] * rng.uniform(0.4, 1.5)
    if "massa" in estresse:
        m.body_mass[env.torso] = env.nominal["body_mass"][env.torso] * rng.uniform(0.8, 1.2)
    if "forca" in estresse:
        forca = rng.uniform(0.7, 1.0, len(env.act_ids))
        m.actuator_gainprm[env.act_ids, 0] = env.nominal["actuator_gainprm"][env.act_ids, 0] * forca
        m.actuator_biasprm[env.act_ids, 1] = env.nominal["actuator_biasprm"][env.act_ids, 1] * forca
        m.actuator_forcerange[env.act_ids] = env.nominal["actuator_forcerange"][env.act_ids] * forca[:, None]
    if "atraso" in estresse:
        atraso = int(rng.integers(1, 3))  # 20 ou 40 ms (o ambiente aplica)
    if "imu" in estresse:
        vies = rng.normal(0, 0.02, 6)     # desvio fixo da IMU
    env.fixed_cmd = np.array([COMANDOS[c][0], 0.0, COMANDOS[c][1]])
    obs, _ = env.reset(seed=seed)
    env.delay = atraso
    prox_empurrao, fim_empurrao, empurrao = rng.uniform(2, 5), -1.0, np.zeros(3)
    inicio = env.d.xpos[env.torso][:2].copy()
    pares_perna = {frozenset((a, b)) for a, b in
                   (("pe_L", "pe_R"), ("canela_g_L", "canela_g_R"), ("coxa_g_L", "coxa_g_R"),
                    ("pe_L", "canela_g_R"), ("pe_R", "canela_g_L"))}
    ids = {frozenset(m.geom(n).id for n in p) for p in pares_perna}
    vel, wz, tilt, torque, jvel, slip, sat = [], [], [], [], [], [], []
    toques, levantadas, no_chao = 0, 0, [True, True]
    done = trunc = False
    while not (done or trunc):
        o = obs.copy()
        if "imu" in estresse:
            o[:6] += vies + rng.normal(0, 0.04, 6)
        if "juntas" in estresse:
            o[11:21] += rng.normal(0, math.radians(1.0), 10)  # leitura e folga das juntas
        aplicar = np.asarray(pol.predict(o, deterministic=True)[0])
        if "empurrao" in estresse:
            if env.t >= prox_empurrao:
                ang, f = rng.uniform(0, 2 * math.pi), rng.uniform(1, 4)
                empurrao = np.array([f * math.cos(ang), f * math.sin(ang), 0.0])
                fim_empurrao, prox_empurrao = env.t + 0.1, env.t + rng.uniform(2, 5)
            env.push, env.push_until = empurrao, fim_empurrao
        obs, _, done, trunc, info = env.step(aplicar)
        d = env.d
        if any(frozenset((c_.geom1, c_.geom2)) in ids for c_ in d.contact[:d.ncon]):
            toques += 1
        for i, g in enumerate(env.feet.values()):
            baixo = d.geom_xpos[g][2] < andar.FOOT_CONTACT_Z
            if no_chao[i] and not baixo:
                levantadas += 1
            no_chao[i] = baixo
            if baixo:
                v = np.zeros(6)
                mujoco.mj_objectVelocity(m, d, mujoco.mjtObj.mjOBJ_GEOM, g, v, 0)
                slip.append(math.hypot(v[3], v[4]))
        tilt.append(env.tilt_deg())
        sat.append(np.abs(aplicar) > 0.95)
        torque.append(np.abs(d.actuator_force[env.act_ids]) / TORQUE_MAX)
        jvel.append(np.abs(d.qvel[env.qvel_ids]))
        if env.t > 2.0:
            vel.append(info["fwd"])
            wz.append(info["wz"])
    cmd = COMANDOS[c]
    return {
        "comando": c, "estresse": estresse, "caiu": bool(done), "tempo_s": round(env.t, 2),
        "erro_vel_cm_s": abs(np.mean(vel) - cmd[0]) * 100 if vel else None,
        "erro_giro": abs(np.mean(wz) - cmd[1]) if wz else None,
        "vel_cm_s": np.mean(vel) * 100 if vel else None,
        "tilt_med": float(np.mean(tilt)), "tilt_max": float(np.max(tilt)),
        "torque_med": float(np.mean(torque)), "torque_p99": float(np.percentile(torque, 99)),
        "jvel_p995": float(np.percentile(jvel, 99.5)), "slip_cm_s": float(np.mean(slip)) * 100 if slip else 0.0,
        "pernas_se_tocam": toques > 0, "deriva_cm": float(np.linalg.norm(env.d.xpos[env.torso][:2] - inicio)) * 100,
        "levantadas_por_s": levantadas / env.t, "saturacao": np.mean(sat, axis=0).tolist(),
    }


def media(eps: list[dict], k: str) -> float | None:
    v = [e[k] for e in eps if e[k] is not None]
    return float(np.mean(v)) if v else None


def resumo(eps: list[dict]) -> dict:
    parado = [e for e in eps if e["comando"] == 0]
    return {
        "tentativas": len(eps), "quedas_pct": 100 * np.mean([e["caiu"] for e in eps]),
        "erro_vel_cm_s": media([e for e in eps if not e["caiu"]], "erro_vel_cm_s"),
        "erro_giro": media([e for e in eps if not e["caiu"]], "erro_giro"),
        "tilt_med": media(eps, "tilt_med"), "tilt_max_p99": float(np.percentile([e["tilt_max"] for e in eps], 99)),
        "torque_med_pct": 100 * media(eps, "torque_med"), "torque_p99_pct": 100 * media(eps, "torque_p99"),
        "jvel_p995": media(eps, "jvel_p995"), "slip_cm_s": media(eps, "slip_cm_s"),
        "pernas_se_tocam_pct": 100 * np.mean([e["pernas_se_tocam"] for e in eps]),
        "parado_deriva_cm": media(parado, "deriva_cm"), "parado_levantadas_por_s": media(parado, "levantadas_por_s"),
    }


# (nome, chave, limite, unidade); passa se o valor for <= limite
PORTAO1 = [("quedas", "quedas_pct", 1.0, "%"), ("erro de velocidade", "erro_vel_cm_s", 1.5, "cm/s"),
           ("inclinação média", "tilt_med", 5.0, "graus"), ("inclinação máxima (99% das tentativas)", "tilt_max_p99", 15.0, "graus"),
           ("parado: deriva em 20 s", "parado_deriva_cm", 5.0, "cm"),
           ("parado: pés saindo do chão", "parado_levantadas_por_s", 0.2, "por s"),
           ("torque médio", "torque_med_pct", 40.0, "% do máximo"), ("torque de pico", "torque_p99_pct", 80.0, "% do máximo"),
           ("velocidade das juntas", "jvel_p995", VEL_MAX, "rad/s"), ("pés arrastando", "slip_cm_s", 2.0, "cm/s"),
           ("pernas se tocando", "pernas_se_tocam_pct", 0.0, "% das tentativas")]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("politica")
    ap.add_argument("--n", type=int, default=50, help="tentativas por comando em cada prova")
    ap.add_argument("--leve", action="store_true", help="física da GPU (4 ms) em vez da precisa")
    ap.add_argument("--nome")
    a = ap.parse_args()
    tarefas = [(1000 * int(bool(s)) + 10 * c + k * 100000, c, s) for s in ((), FATORES)
               for c in range(len(COMANDOS)) for k in range(a.n)]
    um_a_um = [(7000 + 10 * c + k * 100000, c, (f,)) for f in FATORES for c in range(len(COMANDOS)) for k in range(10)]
    with ProcessPoolExecutor(8, initializer=_init, initargs=(str(Path(a.politica).resolve()), a.leve)) as ex:
        eps = list(ex.map(episodio, tarefas, chunksize=2))
        eps_f = list(ex.map(episodio, um_a_um, chunksize=2))
    normal, estresse = [e for e in eps if not e["estresse"]], [e for e in eps if e["estresse"]]
    por_fator = {f: 100 * float(np.mean([e["caiu"] for e in eps_f if tuple(e["estresse"]) == (f,)])) for f in FATORES}
    r1, r2 = resumo(normal), resumo(estresse)
    print(f"\nPORTÃO 1: prova ({r1['tentativas']} tentativas, física {'leve' if a.leve else 'precisa'})")
    linhas = []
    for nome, k, lim, un in PORTAO1:
        v = r1[k]
        ok = v is not None and v <= lim + 1e-9
        linhas.append({"criterio": nome, "valor": v, "limite": lim, "unidade": un, "passa": bool(ok)})
        print(f"  {'PASSA ' if ok else 'FALHA '} {nome:<40} {v if v is None else round(v, 2)!s:>8}  (até {lim} {un})")
    p1 = all(x["passa"] for x in linhas)
    p2 = r2["quedas_pct"] <= 5.0
    print(f"\nPORTÃO 2: estresse ({r2['tentativas']} tentativas): quedas {r2['quedas_pct']:.1f}%  "
          f"{'PASSA' if p2 else 'FALHA'} (até 5%)")
    print("  quedas com uma condição de cada vez: " + ", ".join(f"{f} {v:.0f}%" for f, v in por_fator.items()))
    print(f"\nportão 1: {'CUMPRIDO' if p1 else 'não cumprido'} | portão 2: {'CUMPRIDO' if p2 else 'não cumprido'}")
    juntas = [n.replace("hip_", "quadril ").replace("knee", "joelho").replace("ankle", "tornozelo") for n in andar.LEGS]
    sat = np.mean([e["saturacao"] for e in normal], axis=0)
    print("\ncomando no limite (fração do tempo): " + ", ".join(f"{j} {s:.0%}" for j, s in zip(juntas, sat)))
    print("\npor comando (sem estresse):")
    por_cmd = []
    for c, (f, y) in enumerate(COMANDOS):
        e = [x for x in normal if x["comando"] == c]
        row = {"frente_cm_s": f * 100, "giro": y, **resumo(e), "vel_cm_s": media([x for x in e if not x["caiu"]], "vel_cm_s")}
        por_cmd.append(row)
        print(f"  {f * 100:4.0f} cm/s giro {y:+.1f}: quedas {row['quedas_pct']:5.1f}%  feito "
              f"{row['vel_cm_s'] if row['vel_cm_s'] is None else round(row['vel_cm_s'], 1)} cm/s  "
              f"inclinação {row['tilt_med']:.1f}°  pernas se tocam {row['pernas_se_tocam_pct']:.0f}%")
    out = HERE / "provas"
    out.mkdir(exist_ok=True)
    nome = a.nome or f"{datetime.now():%Y-%m-%d_%H%M}_{Path(a.politica).stem}{'_leve' if a.leve else ''}"
    (out / f"{nome}.json").write_text(json.dumps(
        {"politica": a.politica, "fisica": "leve" if a.leve else "precisa", "n_por_comando": a.n,
         "portao1": linhas, "portao1_cumprido": p1, "portao2_cumprido": p2, "normal": r1, "estresse": r2,
         "quedas_por_fator_pct": por_fator,
         "por_comando": por_cmd, "saturacao": dict(zip(andar.LEGS, sat.tolist()))},
        ensure_ascii=False, indent=2, default=float) + "\n")
    print(f"\nsalvo em sim/provas/{nome}.json")


if __name__ == "__main__":
    main()
