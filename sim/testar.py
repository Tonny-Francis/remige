"""Confere o modelo: ele fica em pé, agacha até a altura da base, e com quanto torque.

    uv run --no-project --with mujoco python -I sim/testar.py [--render]

1. Em pé: segura a pose 0 por 3 s; mede a altura do tronco, a inclinação e o torque de
   cada servo (média do último segundo) contra o máximo do STS3215.
2. Agachada: desce o quadril até a barriga ficar na altura do topo da base (igual à
   animação e ao fit_check), com os pés parados e planos, e mede de novo.
Grava sim/relatorio.json; com --render, renderiza renders/sim_em_pe.png e sim_agachada.png.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import mujoco
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
P = json.loads((ROOT / "params.json").read_text())
SIT_BELLY = 0.159


def sagittal_ik(drop: float) -> tuple[float, float, float]:
    """Deltas de (hip_pitch, knee, ankle) em graus para o quadril descer `drop` com o pé parado."""
    L = P["leg"]
    hip, knee, ankle = (np.array(L[k]) for k in ("hip", "knee", "ankle"))
    l1, l2 = np.linalg.norm(knee - hip), np.linalg.norm(ankle - knee)
    ang = lambda v: math.atan2(v[1], v[0])  # ângulo no plano (frente, altura)
    th0, sh0 = ang(knee - hip), ang(ankle - knee)
    h2 = hip + np.array([0.0, -drop])
    d = ankle - h2
    dist = np.linalg.norm(d)
    # joelho do lado de trás (o joelho dobra para trás): escolhe a solução mais perto do original
    a = math.acos(max(-1, min(1, (l1**2 + dist**2 - l2**2) / (2 * l1 * dist))))
    best = None
    for s in (1, -1):
        t = ang(d) + s * a
        k = h2 + l1 * np.array([math.cos(t), math.sin(t)])
        if best is None or np.linalg.norm(k - knee) < np.linalg.norm(best[1] - knee):
            best = (t, k)
    th1, k1 = best
    sh1 = ang(ankle - k1)
    d_th, d_sh = th1 - th0, sh1 - sh0
    return math.degrees(d_th), math.degrees(d_sh - d_th), math.degrees(-d_sh)


def tilt_deg(m, d) -> float:
    q = d.qpos[3:7]
    up = np.zeros(3)
    mujoco.mju_rotVecQuat(up, np.array([0.0, 0.0, 1.0]), q)
    return math.degrees(math.acos(max(-1.0, min(1.0, up[2]))))


def run(m, d, targets: dict[str, float], seconds: float, ramp: float = 1.0):
    names = [m.actuator(i).name for i in range(m.nu)]
    start = d.ctrl.copy()
    goal = np.array([math.radians(targets.get(n, 0.0)) for n in names])
    steps = int(seconds / m.opt.timestep)
    forces = []
    for i in range(steps):
        t = i * m.opt.timestep
        k = min(1.0, t / ramp)
        d.ctrl[:] = start + (goal - start) * k
        mujoco.mj_step(m, d)
        if t > seconds - 1.0:
            forces.append(d.actuator_force.copy())
    f = np.abs(np.array(forces)).mean(axis=0)
    return {n: round(float(v), 3) for n, v in zip(names, f)}


def summary(m, d, torques: dict[str, float]) -> dict:
    tronco = m.body("tronco").id
    limit = 1.9
    worst = max(torques, key=torques.get)
    return {
        "altura_barriga_m": round(float(d.xpos[tronco][2] + P["body"]["bottom"]), 4),
        "inclinacao_graus": round(tilt_deg(m, d), 1),
        "torque_nm": torques,
        "pior_junta": worst,
        "pior_fracao_do_maximo": round(torques[worst] / limit, 2),
    }


def render(m, d, path: Path) -> None:
    try:
        r = mujoco.Renderer(m, 900, 1200)
    except Exception as exc:  # sem contexto OpenGL
        print(f"sem render: {exc}")
        return
    cam = mujoco.MjvCamera()
    cam.lookat[:] = [0, 0.02, 0.2]
    cam.distance, cam.azimuth, cam.elevation = 1.0, 135, -15
    r.update_scene(d, cam)
    img = r.render()
    try:
        from PIL import Image

        Image.fromarray(img).save(path)
    except ImportError:
        np.save(path.with_suffix(".npy"), img)
    print(f"{path.relative_to(ROOT)}")


def main() -> None:
    m = mujoco.MjModel.from_xml_path(str(HERE / "remige.xml"))
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    total = float(sum(m.body_mass))
    report = {"massa_total_kg": round(total, 3)}

    stand = run(m, d, {}, 3.0)
    report["em_pe"] = summary(m, d, stand)
    if "--render" in sys.argv:
        render(m, d, ROOT / "renders" / "sim_em_pe.png")

    drop = P["body"]["bottom"] - SIT_BELLY
    dh, dk, da = sagittal_ik(drop)
    targets = {}
    for sd in ("L", "R"):
        targets[f"hip_pitch_{sd}"] = dh
        targets[f"knee_{sd}"] = dk
        targets[f"ankle_{sd}"] = da
    sit = run(m, d, targets, 3.0, ramp=1.5)
    report["agachada"] = summary(m, d, sit)
    report["agachada"]["alvo_graus"] = {"hip_pitch": round(dh, 1), "knee": round(dk, 1), "ankle": round(da, 1)}
    if "--render" in sys.argv:
        render(m, d, ROOT / "renders" / "sim_agachada.png")

    (HERE / "relatorio.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


main()
