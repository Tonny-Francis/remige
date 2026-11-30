"""Ambiente de treino: andar seguindo um comando de velocidade.

Mesmo modelo (sim/remige.xml) e as mesmas regras do equilíbrio: o que o robô de verdade
lê, servos com atraso realista, pé apoiado não pode escorregar, perna quase não abre
para o lado. O que muda:

- Comando: a cada episódio (e às vezes no meio), uma velocidade para a frente (0 a 15 cm/s)
  e uma de giro. 15% das vezes o comando é zero: marcar passo no lugar.
- Relógio de passada: um ciclo de 0,9 s diz quando cada pé deveria estar no ar
  (esquerdo de 0 a 30% do ciclo, direito de 50 a 80%). Levantar o pé na hora certa ganha;
  pé no chão na hora de estar no ar perde. Isso ensina a dar passo em vez de arrastar.
  Com comando zero não há relógio: os dois pés ficam no chão. Tronco que sobe e desce ou
  balança custa pontos, para o andar não virar trote.
- Variação: atrito do chão, massa do tronco e força dos servos mudam a cada episódio, e há
  empurrões leves, para a política não decorar a simulação.

Observação (51): gravidade (3), giroscópio (3), comando (3: frente, lado, giro),
relógio (2: seno e cosseno), juntas (10), velocidades (10), as duas
últimas ações (20). O comando chega ao servo com 0 a 40 ms de atraso, sorteado.
Ação (10): quanto cada servo sai da pose de pé, a 50 Hz, filtrado como um servo real.

Eixos do droid: y é a frente, x a direita, z para cima.
"""

from __future__ import annotations

import math
from pathlib import Path

import gymnasium as gym
import mujoco
import numpy as np

import sys as _sys

_sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import servo as servo_real  # noqa: E402
import acao  # noqa: E402

MODEL = Path(__file__).resolve().parents[1] / "remige.xml"
LEGS = acao.LEGS
SUBSTEPS = 10
SCALE = acao.SCALE
MAX_DELAY = 2          # atraso do comando, em passos de 20 ms, sorteado a cada episódio
VEL_EMA = 0.06         # suavização da velocidade na recompensa (~0,3 s, meia passada)
JVEL_SOFT = 4.0        # rad/s; o STS3215 faz ~4,7 sem carga (catálogo)
FOOT_SEP_MIN = 0.070   # distância lateral entre os pés abaixo da qual perde pontos (era 0,065; pernas ainda se tocavam)
FOOT_SEP_MAX_PARADO = 0.10  # parado, acima disto perde pontos (rodada 5 parava com 14 a 15 cm)
PESO_INCLINACAO = 20.0  # tronco inclinado (seno²); era 8 (rodada 5, ~11°), 15 na rodada 7 (~6,6°)
PESO_PE_INCLINADO = 10.0  # pé apoiado inclinado de lado (seno²)
# Cada passo em pé precisa valer mais que as punições somadas; senão cair cedo vira a melhor
# estratégia (rodada 8: episódios de 19 para 11 s enquanto a recompensa subia).
BONUS_VIVO = 2.0   # era 0,5
CUSTO_QUEDA = 50.0  # era 10
ACTION_SCALE = np.array(acao.vetor(SCALE))
FILTER = 0.4
EPISODE_S = 20.0
GAIT_S = 0.9  # passada calma: cada pé 30% do ciclo no ar, os dois no chão em 40%
SWING = {"L": (0.0, 0.3), "R": (0.5, 0.8)}  # fração do ciclo em que cada pé fica no ar
FOOT_CONTACT_Z = 0.012
CLEARANCE = 0.015  # altura de pé que conta como passo bem dado
MAX_FWD, MAX_YAW = 0.15, 0.5


class Andar(gym.Env):
    metadata = {"render_modes": ["rgb_array"], "render_fps": 50}

    def __init__(self, seed: int | None = None, randomize: bool = True, servo: str | None = "12v"):
        self.m = mujoco.MjModel.from_xml_path(str(MODEL))
        self.d = mujoco.MjData(self.m)
        self.randomize = randomize
        self.act_ids = np.array([self.m.actuator(n).id for n in LEGS])
        self.qpos_ids = np.array([self.m.jnt_qposadr[self.m.joint(n).id] for n in LEGS])
        self.qvel_ids = np.array([self.m.jnt_dofadr[self.m.joint(n).id] for n in LEGS])
        self.side_ids = np.array([i for i, n in enumerate(LEGS) if n.startswith(("hip_roll", "hip_yaw"))])
        self.torso = self.m.body("tronco").id
        self.feet = {"L": self.m.geom("pe_L").id, "R": self.m.geom("pe_R").id}
        self.gyro = self.m.sensor("giro").adr[0]
        # valores nominais, para a variação de cada episódio
        self.mass0 = float(self.m.body_mass[self.torso])
        self.masses0 = self.m.body_mass.copy()
        self.inertia0 = self.m.body_inertia.copy()
        self.imu_vies = np.zeros(6)
        self.fric0 = self.m.geom_friction[[self.feet["L"], self.feet["R"]], 0].copy()
        self.kp0 = self.m.actuator_gainprm[self.act_ids, 0].copy()
        self.observation_space = gym.spaces.Box(-np.inf, np.inf, (51,), np.float32)
        self.action_space = gym.spaces.Box(-1.0, 1.0, (10,), np.float32)
        self.rng = np.random.default_rng(seed)
        self.renderer = None
        self.cmd = np.zeros(3)
        self.fixed_cmd: np.ndarray | None = None
        # sim/servo.py: envelope do servo real (torque × velocidade × tensão); None = atuador ideal
        self.servos = None
        if servo is not None:
            bat = "3s" if servo == "12v" else "2s"
            self.servos = servo_real.Servos(self.m, self.act_ids, self.qvel_ids, servo, bat, "nominal")
            if servo == servo_real.TREINO["variante"]:
                self.servos.v_aberto = servo_real.TREINO["tensao_fixa"]
        self._reset_state()

    # -- variação e comando
    def _randomize(self) -> None:
        if not self.randomize:
            return
        V = acao.VARIACAO
        k = self.rng.uniform(*V["massa"], len(self.masses0))  # cada corpo pesa um pouco diferente
        self.m.body_mass[:] = self.masses0 * k
        self.m.body_inertia[:] = self.inertia0 * k[:, None]
        self.imu_vies = self.rng.normal(0, V["imu_vies"], 6)  # IMU montada um pouco torta
        f = self.rng.uniform(*V["atrito"])  # porcelanato com poeira a borracha
        for i, g in enumerate((self.feet["L"], self.feet["R"])):
            self.m.geom_friction[g, 0] = self.fric0[i] * f
        kp = self.kp0 * self.rng.uniform(*V["kp"], len(self.kp0))
        self.m.actuator_gainprm[self.act_ids, 0] = kp
        self.m.actuator_biasprm[self.act_ids, 1] = -kp

    def _new_cmd(self) -> None:
        if self.fixed_cmd is not None:
            self.cmd = self.fixed_cmd.copy()
        elif self.rng.random() < 0.2:
            self.cmd = np.zeros(3)
        else:
            self.cmd = np.array([self.rng.uniform(0.0, MAX_FWD), 0.0, self.rng.uniform(-MAX_YAW, MAX_YAW)])
            if self.rng.random() < 0.3:
                self.cmd[2] = 0.0
        self.next_cmd = self.t + self.rng.uniform(4.0, 10.0)

    def _reset_state(self) -> None:
        self._randomize()
        if getattr(self, "servos", None) is not None:
            if self.randomize:
                self.servos.sortear(self.rng)
            self.servos.reset()
        self.calor = np.zeros(10)
        mujoco.mj_resetData(self.m, self.d)
        # pose inicial um pouco diferente a cada vez; limitada a ±0,04 rad: com mais que isso os pés
        # podiam começar sobrepostos (eram as "pernas se tocando" da prova, sempre em t = 0,02 s)
        self.d.qpos[self.qpos_ids] += np.clip(self.rng.normal(0, 0.03, 10), -0.04, 0.04)
        mujoco.mj_forward(self.m, self.d)
        self.z0 = float(self.d.xpos[self.torso][2])
        self.last = np.zeros(10)
        self.last2 = np.zeros(10)
        self.target = np.zeros(10)
        self.vel_f = 0.0
        self.delay = int(self.rng.integers(0, MAX_DELAY + 1)) if self.randomize else 0
        self.t = 0.0
        self.phase0 = self.rng.uniform(0, 1)
        self._new_cmd()
        self.sum_fwd = self.sum_cmd = 0.0
        self.n_steps = 0
        self.next_push = self.rng.uniform(2.0, 5.0)
        self.push_until = -1.0
        self.push = np.zeros(3)

    # -- leituras
    def _R(self) -> np.ndarray:
        return self.d.xmat[self.torso].reshape(3, 3)

    def phase(self) -> float:
        return (self.phase0 + self.t / GAIT_S) % 1.0

    def _obs(self) -> np.ndarray:
        R = self._R()
        g = R.T @ np.array([0.0, 0.0, -1.0])
        ph = 2 * math.pi * self.phase()
        # parado não tem passada: o relógio some, para a política não seguir o ritmo
        relogio = [0.0, 0.0] if self.standing() else [math.sin(ph), math.cos(ph)]
        o = np.concatenate([
            g,
            self.d.sensordata[self.gyro:self.gyro + 3] * 0.25,
            self.cmd * np.array([5.0, 5.0, 1.0]),
            relogio,
            self.d.qpos[self.qpos_ids],
            self.d.qvel[self.qvel_ids] * 0.05,
            self.last,
            self.last2,
        ])
        if self.randomize:
            V = acao.VARIACAO
            o[:6] += self.imu_vies + self.rng.normal(0, V["imu_ruido"], 6)  # IMU: erro fixo e ruído
            o[11:21] += self.rng.normal(0, V["juntas_ruido"], 10)  # leitura e folga das juntas
        return o.astype(np.float32)

    def standing(self) -> bool:
        return abs(self.cmd[0]) < 0.01 and abs(self.cmd[2]) < 0.05

    def tilt_deg(self) -> float:
        return math.degrees(math.acos(max(-1.0, min(1.0, float(self._R()[2, 2])))))

    def body_velocity(self) -> tuple[float, float, float]:
        """(frente, lado, giro) no referencial do tronco, só no plano do chão."""
        v = np.zeros(6)
        mujoco.mj_objectVelocity(self.m, self.d, mujoco.mjtObj.mjOBJ_BODY, self.torso, v, 0)
        R = self._R()
        fwd = R[:, 1].copy()
        fwd[2] = 0
        fwd /= np.linalg.norm(fwd) + 1e-9
        right = np.array([fwd[1], -fwd[0], 0.0])
        lin = v[3:]
        return float(lin @ fwd), float(lin @ right), float(v[2])

    def _calor(self, dt: float) -> float:
        """Custo do calor nos servos: perda no cobre agora e média acima do limite."""
        v = self.servos.v if self.servos is not None else servo_real.VARIANTES[servo_real.TREINO["variante"]]
        p = servo_real.perda(np, self.d.actuator_force[self.act_ids], v)
        self.calor += (dt / servo_real.CALOR_EMA_S) * (p - self.calor)
        return float(servo_real.custo_calor(np, p, self.calor))

    # -- gym
    def reset(self, *, seed: int | None = None, options=None):
        if seed is not None:
            self.rng = np.random.default_rng(seed)
        self._reset_state()
        return self._obs(), {}

    def step(self, action):
        a = np.clip(np.asarray(action, dtype=np.float64), -1, 1)
        applied = (a, self.last, self.last2)[self.delay]  # o servo recebe com atraso
        self.target = self.target + FILTER * (applied - self.target)
        self.d.ctrl[self.act_ids] = self.target * ACTION_SCALE
        if self.randomize and self.t >= self.next_push:
            ang = self.rng.uniform(0, 2 * math.pi)
            f = self.rng.uniform(1.0, 4.0)
            self.push = np.array([f * math.cos(ang), f * math.sin(ang), 0.0])
            self.push_until = self.t + 0.1
            self.next_push = self.t + self.rng.uniform(2.0, 5.0)
        self.d.xfrc_applied[self.torso, :3] = self.push if self.t < self.push_until else 0.0
        for _ in range(SUBSTEPS):
            if self.servos is not None:
                self.servos.aplicar(self.m, self.d)
            mujoco.mj_step(self.m, self.d)
        self.t += SUBSTEPS * self.m.opt.timestep
        if self.t >= self.next_cmd:
            self._new_cmd()

        tilt = self.tilt_deg()
        z = float(self.d.xpos[self.torso][2])
        fell = tilt > 40 or z < self.z0 - 0.07
        fwd, lat, wz = self.body_velocity()

        # seguir o comando
        # velocidade suavizada: a oscilação dentro da passada não conta como erro
        self.vel_f += VEL_EMA * (fwd - self.vel_f)
        r_vel = 1.5 * math.exp(-((self.vel_f - self.cmd[0]) ** 2 + lat ** 2) / 0.0016) - 3.0 * abs(self.vel_f - self.cmd[0])
        r_yaw = 0.6 * math.exp(-((wz - self.cmd[2]) ** 2) / 0.1)
        # passada: cada pé no ar na hora dele, firme no chão no resto
        ph = self.phase()
        r_gait, slip = 0.0, 0.0
        standing = self.standing()  # parado: os dois pés no chão
        for side, g in self.feet.items():
            h = float(self.d.geom_xpos[g][2])
            down = h < FOOT_CONTACT_Z
            lo, hi = SWING[side]
            if lo <= ph < hi and not standing:
                r_gait += 0.6 * min(max(h - FOOT_CONTACT_Z, 0.0), CLEARANCE) / CLEARANCE - (0.4 if down else 0.0)
            else:
                r_gait += 0.2 if down else -0.2
                if down:
                    v = np.zeros(6)
                    mujoco.mj_objectVelocity(self.m, self.d, mujoco.mjtObj.mjOBJ_GEOM, g, v, 0)
                    slip += float(v[3] ** 2 + v[4] ** 2)
        R = self._R()
        up = float(R[2, 2])
        lean = float(R[2, 0] ** 2 + R[2, 1] ** 2)  # inclinação do tronco (seno ao quadrado)
        pl, pr = (self.d.geom_xpos[g] for g in self.feet.values())
        right = np.array([R[0, 0], R[1, 0]])
        right = right / (np.linalg.norm(right) + 1e-9)
        sep = float((pr[:2] - pl[:2]) @ right)
        extra = PESO_INCLINACAO * lean + 20.0 * max(0.0, FOOT_SEP_MIN - sep)
        # pé plano: o tornozelo só dobra para a frente e para trás, então pé apoiado inclinado de
        # lado fica na borda da sola (rodada 5: 9° em média parado)
        for g in self.feet.values():
            if float(self.d.geom_xpos[g][2]) < FOOT_CONTACT_Z:
                extra += PESO_PE_INCLINADO * float(self.d.geom_xmat[g][6]) ** 2  # R[2, 0]²
        if self.standing():  # parado: pés na largura do quadril, sem abrir em "V"
            extra += 20.0 * max(0.0, sep - FOOT_SEP_MAX_PARADO)
        extra += 0.02 * float(np.sum(np.maximum(np.abs(self.d.qvel[self.qvel_ids]) - JVEL_SOFT, 0.0) ** 2))
        if standing:
            lifted = sum(float(self.d.geom_xpos[g][2] >= FOOT_CONTACT_Z) for g in self.feet.values())
            extra += 2.0 * lifted + 0.05 * float(np.sum(self.d.qvel[self.qvel_ids] ** 2))  # parado de verdade
        tv = np.zeros(6)
        mujoco.mj_objectVelocity(self.m, self.d, mujoco.mjtObj.mjOBJ_BODY, self.torso, tv, 0)
        calor = self._calor(SUBSTEPS * self.m.opt.timestep)
        shake = 5.0 * tv[5] ** 2 + 0.1 * (tv[0] ** 2 + tv[1] ** 2)  # sobe e desce, e balança
        r = (
            BONUS_VIVO
            + r_vel
            + r_yaw
            + r_gait
            - 2.0 * (1 - up)
            - 3.0 * abs(z - self.z0)
            - 40.0 * slip
            - shake
            - extra
            - 0.05 * float(np.sum((a - self.last) ** 2))
            - 0.0005 * float(np.sum(self.d.qvel[self.qvel_ids] ** 2))
            - calor
            - 1.0 * float(np.sum(self.d.qpos[self.qpos_ids][self.side_ids] ** 2))
        )
        if fell:
            r -= CUSTO_QUEDA
        self.last2 = self.last
        self.last = a
        truncated = self.t >= EPISODE_S
        self.sum_fwd += fwd
        self.sum_cmd += float(self.cmd[0])
        self.n_steps += 1
        info = {"fwd": fwd, "cmd_fwd": float(self.cmd[0]), "wz": wz, "cmd_yaw": float(self.cmd[2]),
                "fwd_med": self.sum_fwd / self.n_steps, "cmd_med": self.sum_cmd / self.n_steps}
        return self._obs(), r, fell, truncated, info

    def render(self):
        if self.renderer is None:
            self.renderer = mujoco.Renderer(self.m, 480, 640)
            self.cam = mujoco.MjvCamera()
            self.cam.distance, self.cam.azimuth, self.cam.elevation = 1.2, 135, -15
        self.cam.lookat[:] = [self.d.xpos[self.torso][0], self.d.xpos[self.torso][1], 0.2]
        self.renderer.update_scene(self.d, self.cam)
        return self.renderer.render()
