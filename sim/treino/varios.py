"""Janela 3D com vários Rémiges no mesmo chão, todos com a mesma política.

    uv run --no-project --with mujoco --with gymnasium --with stable-baselines3 \\
        mjpython -I sim/treino/varios.py [N]          # N cópias (padrão 8), em grade

No treino cada cópia vive no seu próprio mundo; aqui elas ficam lado a lado só para ver.
Cada uma leva os seus empurrões e, quando cai, volta para o lugar. A política é recarregada
sempre que o treino salva uma nova (sim/treino/politica.zip).
"""

from __future__ import annotations

import copy
import math
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import mujoco
import mujoco.viewer
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from equilibrio import ACTION_SCALE, EPISODE_S, LEGS, MODEL, SUBSTEPS, filtered  # noqa: E402

POLICY = HERE / "politica.zip"
SPACING = 0.7
REF_ATTRS = ("joint", "geom1", "geom2", "site", "objname", "body")


def build(n: int) -> str:
    """O remige.xml com o tronco (e tudo dele) repetido n vezes, nomes com prefixo r<i>_."""
    tree = ET.parse(MODEL)
    root = tree.getroot()
    world = root.find("worldbody")
    torso = world.find("body[@name='tronco']")
    world.remove(torso)
    acts = root.find("actuator")
    sens = root.find("sensor")
    pairs = root.find("contact")
    act0, sens0, pair0 = list(acts), list(sens), list(pairs)
    for e in act0:
        acts.remove(e)
    for e in sens0:
        sens.remove(e)
    for e in pair0:
        pairs.remove(e)
    cols = math.ceil(math.sqrt(n * 2))
    for i in range(n):
        p = f"r{i}_"
        b = copy.deepcopy(torso)
        for el in b.iter():
            if "name" in el.attrib:
                el.set("name", p + el.get("name"))
        x = (i % cols - (cols - 1) / 2) * SPACING
        y = (i // cols) * SPACING
        b.set("pos", f"{x:.3f} {y:.3f} 0")
        world.append(b)
        for src, parent in ((act0, acts), (sens0, sens), (pair0, pairs)):
            for e in src:
                c = copy.deepcopy(e)
                c.set("name", p + c.get("name")) if "name" in c.attrib else None
                for a in REF_ATTRS:
                    if a in c.attrib and c.get(a) != "chao":
                        c.set(a, p + c.get(a))
                parent.append(c)
    # os caminhos das malhas são relativos ao remige.xml
    compiler = root.find("compiler")
    compiler.set("meshdir", str(MODEL.parent))
    return ET.tostring(root, encoding="unicode")


class Copia:
    def __init__(self, m, d, i: int, rng):
        p = f"r{i}_"
        self.m, self.d, self.rng = m, d, rng
        self.act_ids = np.array([m.actuator(p + n).id for n in LEGS])
        self.qpos = np.array([m.jnt_qposadr[m.joint(p + n).id] for n in LEGS])
        self.qvel = np.array([m.jnt_dofadr[m.joint(p + n).id] for n in LEGS])
        self.free_q = m.jnt_qposadr[m.joint(p + "raiz").id]
        self.free_v = m.jnt_dofadr[m.joint(p + "raiz").id]
        self.torso = m.body(p + "tronco").id
        self.gyro = m.sensor(p + "giro").adr[0]
        self.reset()

    def reset(self) -> None:
        m, d = self.m, self.d
        d.qpos[self.free_q:self.free_q + 7] = m.qpos0[self.free_q:self.free_q + 7]
        d.qvel[self.free_v:self.free_v + 6] = 0
        d.qpos[self.qpos] = m.qpos0[self.qpos] + self.rng.normal(0, 0.03, len(self.qpos))
        d.qvel[self.qvel] = 0
        self.last = np.zeros(10)
        self.target = np.zeros(10)
        self.t = 0.0
        self.next_push = self.rng.uniform(1.0, 3.0)
        self.push_until = -1.0
        self.push = np.zeros(3)
        self.z0 = None

    def obs(self) -> np.ndarray:
        R = self.d.xmat[self.torso].reshape(3, 3)
        g = R.T @ np.array([0.0, 0.0, -1.0])
        return np.concatenate([g, self.d.sensordata[self.gyro:self.gyro + 3] * 0.25, self.d.qpos[self.qpos],
                               self.d.qvel[self.qvel] * 0.05, self.last]).astype(np.float32)

    def act(self, a: np.ndarray) -> None:
        a = np.clip(a, -1, 1)
        self.target = filtered(self.target, a)
        self.d.ctrl[self.act_ids] = self.target * ACTION_SCALE
        self.last = a
        if self.t >= self.next_push:
            ang = self.rng.uniform(0, 2 * math.pi)
            f = self.rng.uniform(3.0, 9.0)
            self.push = np.array([f * math.cos(ang), f * math.sin(ang), 0.0])
            self.push_until = self.t + 0.1
            self.next_push = self.t + self.rng.uniform(1.0, 3.0)
        self.d.xfrc_applied[self.torso, :3] = self.push if self.t < self.push_until else 0.0

    def check(self, dt: float) -> bool:
        """Avança o relógio da cópia; True se ela caiu ou acabou o episódio."""
        self.t += dt
        z = float(self.d.xpos[self.torso][2])
        if self.z0 is None:
            self.z0 = z
        g = self.d.xmat[self.torso].reshape(3, 3)[2, 2]  # cosseno da inclinação
        fell = g < math.cos(math.radians(40)) or z < self.z0 - 0.06
        return fell or self.t >= EPISODE_S


def main() -> None:
    from stable_baselines3 import PPO

    n = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    m = mujoco.MjModel.from_xml_string(build(n))
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    rng = np.random.default_rng(0)
    copies = [Copia(m, d, i, rng) for i in range(n)]
    mujoco.mj_forward(m, d)
    stamp, pol, falls = None, None, 0
    dt = SUBSTEPS * m.opt.timestep
    with mujoco.viewer.launch_passive(m, d) as v:
        v.cam.lookat[:] = [0, SPACING * 0.5, 0.2]
        v.cam.distance, v.cam.azimuth, v.cam.elevation = 2.6, 120, -22
        last_report = time.time()
        while v.is_running():
            t0 = time.time()
            if POLICY.exists() and POLICY.stat().st_mtime != stamp:
                stamp = POLICY.stat().st_mtime
                try:
                    pol = PPO.load(POLICY, device="cpu")
                except Exception:  # o treino ainda está gravando: fica com a anterior
                    stamp = None
                    continue
                print(f"política nova carregada ({time.strftime('%H:%M:%S')})", flush=True)
            obs = np.stack([c.obs() for c in copies])
            acts = np.zeros((n, 10)) if pol is None else pol.predict(obs, deterministic=True)[0]
            for c, a in zip(copies, acts):
                c.act(a)
            for _ in range(SUBSTEPS):
                mujoco.mj_step(m, d)
            for c in copies:
                if c.check(dt):
                    falls += int(c.t < EPISODE_S)
                    c.reset()
            mujoco.mj_forward(m, d)
            v.sync()
            if time.time() - last_report > 10:
                print(f"quedas nos últimos 10 s: {falls}", flush=True)
                falls, last_report = 0, time.time()
            time.sleep(max(0.0, dt - (time.time() - t0)))


if __name__ == "__main__":
    main()
