"""Ambiente de treino: ficar em pé e aguentar empurrões.

É o teste da cadeia de treino no Mac (CPU): mesmo modelo (sim/remige.xml), o que o robô
de verdade lê (IMU e servos) e um atuador de posição por servo. Se a política aprende a
se equilibrar aqui, a estrutura serve para o andar na GPU.

Observação (36 números, o que existe no robô):
  gravidade no referencial do tronco (3), giroscópio (3), ângulo das 10 juntas das
  pernas (10), velocidade delas (10), última ação (10).
Ação (10): quanto cada servo das pernas sai da pose de pé, a 50 Hz: até ±0,25 rad em
  pitch, joelho e tornozelo; ±0,10 no roll e ±0,05 no yaw (a perna não abre para o lado).
Empurrão: de 1 a 3 s, uma força horizontal de direção sorteada no tronco por 0,1 s.
"""

from __future__ import annotations

import math
from pathlib import Path

import gymnasium as gym
import mujoco
import numpy as np

MODEL = Path(__file__).resolve().parents[1] / "remige.xml"
LEGS = [f"{j}_{s}" for s in ("L", "R") for j in ("hip_yaw", "hip_roll", "hip_pitch", "knee", "ankle")]
SUBSTEPS = 10  # 0,002 s × 10 = 50 Hz
# Quanto cada servo pode sair da pose de pé (rad). A perna de ave trabalha para a frente
# e para trás (pitch, joelho, tornozelo); abrir para o lado (roll) e girar (yaw) ficam
# pequenos, só para corrigir.
SCALE = {"hip_yaw": 0.05, "hip_roll": 0.10, "hip_pitch": 0.25, "knee": 0.25, "ankle": 0.25}
ACTION_SCALE = np.array([SCALE[n.rsplit("_", 1)[0]] for n in LEGS])
EPISODE_S = 10.0
# O alvo de cada servo segue o comando com atraso (servo de verdade não pula na hora):
# a cada passo de 20 ms anda 40% do caminho, ~45 ms de constante de tempo.
FILTER = 0.4
FOOT_CONTACT_Z = 0.012  # pé abaixo disto conta como apoiado


def filtered(prev: np.ndarray, a: np.ndarray) -> np.ndarray:
    return prev + FILTER * (a - prev)


class Equilibrio(gym.Env):
    metadata = {"render_modes": ["rgb_array"], "render_fps": 50}

    def __init__(self, push_n: tuple[float, float] = (3.0, 7.0), render_mode: str | None = None, seed: int | None = None):
        self.m = mujoco.MjModel.from_xml_path(str(MODEL))
        self.d = mujoco.MjData(self.m)
        self.push_n = push_n
        self.render_mode = render_mode
        self.act_ids = np.array([self.m.actuator(n).id for n in LEGS])
        self.qpos_ids = np.array([self.m.jnt_qposadr[self.m.joint(n).id] for n in LEGS])
        self.qvel_ids = np.array([self.m.jnt_dofadr[self.m.joint(n).id] for n in LEGS])
        self.torso = self.m.body("tronco").id
        self.feet = [self.m.geom("pe_L").id, self.m.geom("pe_R").id]  # a sola, não o tornozelo
        self.side_ids = np.array([i for i, n in enumerate(LEGS) if n.startswith(("hip_roll", "hip_yaw"))])
        self.gyro = self.m.sensor("giro").adr[0]
        self.observation_space = gym.spaces.Box(-np.inf, np.inf, (36,), np.float32)
        self.action_space = gym.spaces.Box(-1.0, 1.0, (10,), np.float32)
        self.rng = np.random.default_rng(seed)
        self.renderer = None
        self._reset_state()

    # -- helpers
    def _reset_state(self) -> None:
        mujoco.mj_resetData(self.m, self.d)
        self.d.qpos[self.qpos_ids] += self.rng.normal(0, 0.03, 10)
        mujoco.mj_forward(self.m, self.d)
        self.z0 = float(self.d.xpos[self.torso][2])
        self.last = np.zeros(10)
        self.target = np.zeros(10)
        self.t = 0.0
        self.next_push = self.rng.uniform(1.0, 3.0)
        self.push_until = -1.0
        self.push = np.zeros(3)

    def _gravity(self) -> np.ndarray:
        R = self.d.xmat[self.torso].reshape(3, 3)
        return R.T @ np.array([0.0, 0.0, -1.0])

    def _obs(self) -> np.ndarray:
        return np.concatenate([
            self._gravity(),
            self.d.sensordata[self.gyro:self.gyro + 3] * 0.25,
            self.d.qpos[self.qpos_ids],
            self.d.qvel[self.qvel_ids] * 0.05,
            self.last,
        ]).astype(np.float32)

    def tilt_deg(self) -> float:
        return math.degrees(math.acos(max(-1.0, min(1.0, -self._gravity()[2]))))

    # -- gym
    def reset(self, *, seed: int | None = None, options=None):
        if seed is not None:
            self.rng = np.random.default_rng(seed)
        self._reset_state()
        return self._obs(), {}

    def step(self, action):
        a = np.clip(np.asarray(action, dtype=np.float64), -1, 1)
        self.target = filtered(self.target, a)
        self.d.ctrl[self.act_ids] = self.target * ACTION_SCALE
        if self.t >= self.next_push:
            ang = self.rng.uniform(0, 2 * math.pi)
            f = self.rng.uniform(*self.push_n)
            self.push = np.array([f * math.cos(ang), f * math.sin(ang), 0.0])
            self.push_until = self.t + 0.1
            self.next_push = self.t + self.rng.uniform(1.0, 3.0)
        self.d.xfrc_applied[self.torso, :3] = self.push if self.t < self.push_until else 0.0
        for _ in range(SUBSTEPS):
            mujoco.mj_step(self.m, self.d)
        self.t += SUBSTEPS * self.m.opt.timestep

        tilt = self.tilt_deg()
        z = float(self.d.xpos[self.torso][2])
        fell = tilt > 40 or z < self.z0 - 0.06
        up = math.cos(math.radians(tilt))
        slip = 0.0  # pé apoiado que desliza: o "arrastar vibrando"
        for f in self.feet:
            if self.d.geom_xpos[f][2] < FOOT_CONTACT_Z:
                v = np.zeros(6)
                mujoco.mj_objectVelocity(self.m, self.d, mujoco.mjtObj.mjOBJ_GEOM, f, v, 0)
                slip += float(v[3] ** 2 + v[4] ** 2)
        r = (
            2.0
            + 1.0 * up
            - 3.0 * abs(z - self.z0)
            - 0.3 * float(np.sum((a - self.last) ** 2))
            - 40.0 * slip
            - 0.002 * float(np.sum(self.d.qvel[self.qvel_ids] ** 2))
            - 0.02 * float(np.sum((self.d.actuator_force[self.act_ids] / 1.9) ** 2))
            - 2.0 * float(np.sum(self.d.qpos[self.qpos_ids][self.side_ids] ** 2))  # perna aberta ou girada
        )
        if fell:
            r -= 20.0
        self.last = a
        truncated = self.t >= EPISODE_S
        return self._obs(), r, fell, truncated, {"tilt": tilt, "z": z}

    def render(self):
        if self.renderer is None:
            self.renderer = mujoco.Renderer(self.m, 480, 640)
            self.cam = mujoco.MjvCamera()
            self.cam.distance, self.cam.azimuth, self.cam.elevation = 1.1, 135, -12
        self.cam.lookat[:] = [self.d.xpos[self.torso][0], self.d.xpos[self.torso][1], 0.2]
        self.renderer.update_scene(self.d, self.cam)
        return self.renderer.render()
