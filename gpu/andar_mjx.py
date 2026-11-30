"""O ambiente do andar (sim/treino/andar.py) em MJX/JAX, para treinar na GPU.

Servo real (sim/servo.py): envelope torque × velocidade × tensão e custo do calor, iguais ao
do Mac. Sem a queda de tensão do pack (o sorteio de 10,5 a 12,6 V cobre) e sem o corte por
sobrecarga de 2 s.

Mesma observação (41), mesma ação (10), mesma recompensa e mesmas regras do treino no
Mac, para a política do Mac servir de ponto de partida aqui. Diferenças pequenas, por
ser JAX: as velocidades do tronco e dos pés saem da diferença de posição entre dois
passos de controle (no Mac saem do mj_objectVelocity), e a variação de atrito, massa e
força dos servos vem do randomization_fn do Brax (uma por robô).
"""

from __future__ import annotations

import sys
from pathlib import Path

import jax
import jax.numpy as jnp
import mujoco
from brax.envs.base import Env, State
from mujoco import mjx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))
import servo as servo_real  # noqa: E402  (envelope e calor, iguais ao do Mac)
import acao  # noqa: E402  (juntas e escala da ação, iguais às do Mac)

VAR = servo_real.VARIANTES[servo_real.TREINO["variante"]]
MODEL = ROOT / "sim" / "remige_fisica.xml"
LEGS = acao.LEGS
SUBSTEPS = 5
TIMESTEP = 0.004  # física mais leve que a do Mac (0,002 s), para a GPU render
SCALE = acao.SCALE
MAX_DELAY = 2
VEL_EMA = 0.06
JVEL_SOFT = 4.0
FOOT_SEP_MIN = 0.070
FOOT_SEP_MAX_PARADO = 0.10
PESO_INCLINACAO = 20.0
PESO_PE_INCLINADO = 10.0
BONUS_VIVO = 2.0   # iguais ao Mac: em pé precisa valer mais que as punições
CUSTO_QUEDA = 50.0
FILTER = 0.4
GAIT_S = 0.9
SWING = ((0.0, 0.3), (0.5, 0.8))  # esquerdo, direito
FOOT_CONTACT_Z = 0.012
CLEARANCE = 0.015
MAX_FWD, MAX_YAW = 0.15, 0.5


class AndarMJX(Env):
    def __init__(self, randomize: bool = True):
        self.mj = mujoco.MjModel.from_xml_path(str(MODEL))
        # O padrão do MuJoCo (100 iterações do solver) é lento demais no MJX.
        self.mj.opt.timestep = TIMESTEP
        self.mj.opt.iterations = 4
        self.mj.opt.ls_iterations = 8
        self.sys = mjx.put_model(self.mj)
        self.randomize_obs = randomize
        m = self.mj
        self.act_ids = jnp.array([m.actuator(n).id for n in LEGS])
        self.qpos_ids = jnp.array([m.jnt_qposadr[m.joint(n).id] for n in LEGS])
        self.qvel_ids = jnp.array([m.jnt_dofadr[m.joint(n).id] for n in LEGS])
        side = [i for i, n in enumerate(LEGS) if n.startswith(("hip_roll", "hip_yaw"))]
        self.side_ids = jnp.array(side)
        self.torso = m.body("tronco").id
        self.feet = jnp.array([m.geom("pe_L").id, m.geom("pe_R").id])
        self.scale = jnp.array(acao.vetor(SCALE))
        self.dt = SUBSTEPS * m.opt.timestep
        d = mujoco.MjData(m)
        mujoco.mj_forward(m, d)
        self.z0 = float(d.xpos[self.torso][2])

    # -- brax
    @property
    def observation_size(self) -> int:
        return 51

    @property
    def action_size(self) -> int:
        return 10

    @property
    def backend(self) -> str:
        return "mjx"

    # -- auxiliares
    def _obs(self, data, info, rng):
        R = data.xmat[self.torso]
        g = R.T @ jnp.array([0.0, 0.0, -1.0])
        w = R.T @ data.cvel[self.torso, :3]
        ph = 2 * jnp.pi * self._phase(info)
        # parado não tem passada: o relógio some, para a política não seguir o ritmo
        cmd = info["cmd"]
        parado = (jnp.abs(cmd[0]) < 0.01) & (jnp.abs(cmd[2]) < 0.05)
        relogio = jnp.where(parado, 0.0, jnp.array([jnp.sin(ph), jnp.cos(ph)]))
        o = jnp.concatenate([
            g, w * 0.25, info["cmd"] * jnp.array([5.0, 5.0, 1.0]), relogio,
            data.qpos[self.qpos_ids], data.qvel[self.qvel_ids] * 0.05, info["last"], info["last2"],
        ])
        V = acao.VARIACAO
        k1, k2 = jax.random.split(rng)
        imu = (info["imu_vies"] + jax.random.normal(k1, (6,)) * V["imu_ruido"]) * self.randomize_obs
        juntas = jax.random.normal(k2, (10,)) * V["juntas_ruido"] * self.randomize_obs
        return o.at[:6].add(imu).at[11:21].add(juntas)

    def _phase(self, info):
        return jnp.mod(info["phase0"] + info["t"] / GAIT_S, 1.0)

    def _new_cmd(self, rng, t):
        k1, k2, k3, k4, k5 = jax.random.split(rng, 5)
        fwd = jax.random.uniform(k1, minval=0.0, maxval=MAX_FWD)
        yaw = jax.random.uniform(k2, minval=-MAX_YAW, maxval=MAX_YAW)
        yaw = jnp.where(jax.random.uniform(k3) < 0.3, 0.0, yaw)
        zero = jax.random.uniform(k4) < 0.2
        cmd = jnp.where(zero, jnp.zeros(3), jnp.array([fwd, 0.0, yaw]))
        return cmd, t + jax.random.uniform(k5, minval=4.0, maxval=10.0)

    def _bateria(self, rng):
        """Tensão da bateria e força de cada servo, sorteadas por episódio."""
        k1, k2 = jax.random.split(rng)
        if not self.randomize_obs:
            return jnp.asarray(servo_real.TREINO["tensao_fixa"]), jnp.ones(10)
        lo, hi = servo_real.TREINO["tensao"]
        flo, fhi = servo_real.TREINO["forca"]
        return jax.random.uniform(k1, minval=lo, maxval=hi), jax.random.uniform(k2, (10,), minval=flo, maxval=fhi)

    def reset(self, rng) -> State:
        rng, k_q, k_c, k_p, k_ph, k_o, k_d = jax.random.split(rng, 7)
        rng, k_b = jax.random.split(rng)
        tensao, forca = self._bateria(k_b)
        qpos = jnp.array(self.mj.qpos0).at[self.qpos_ids].add(jnp.clip(jax.random.normal(k_q, (10,)) * 0.03, -0.04, 0.04))
        data = mjx.make_data(self.sys).replace(qpos=qpos)
        data = mjx.forward(self.sys, data)
        cmd, next_cmd = self._new_cmd(k_c, 0.0)
        info = {
            "rng": rng, "t": jnp.zeros(()), "target": jnp.zeros(10), "last": jnp.zeros(10), "cmd": cmd,
            "last2": jnp.zeros(10), "vel_f": jnp.zeros(()),
            "delay": jax.random.randint(k_d, (), 0, MAX_DELAY + 1) * int(self.randomize_obs),
            "next_cmd": next_cmd, "phase0": jax.random.uniform(k_ph), "next_push": jax.random.uniform(k_p, minval=2.0, maxval=5.0),
            "push_until": jnp.zeros(()) - 1.0, "push": jnp.zeros(3),
            "prev_torso": data.xpos[self.torso], "prev_feet": data.geom_xpos[self.feet],
            "tensao": tensao, "forca": forca, "calor": jnp.zeros(10),
            "imu_vies": jax.random.normal(jax.random.fold_in(k_b, 7), (6,)) * acao.VARIACAO["imu_vies"],
        }
        obs = self._obs(data, info, k_o)
        metrics = {"fwd": jnp.zeros(()), "cmd_fwd": cmd[0], "quedas": jnp.zeros(()), "calor_w": jnp.zeros(())}
        return State(data, obs, jnp.zeros(()), jnp.zeros(()), metrics, info)

    def step(self, state: State, action) -> State:
        info = dict(state.info)
        rng, k_cmd, k_push, k_f, k_obs, k_d = jax.random.split(info["rng"], 6)
        a = jnp.clip(action, -1.0, 1.0)
        data = state.pipeline_state
        # O auto-reset do Brax volta a física ao começo, mas não o info: sem isto o primeiro
        # passo depois de uma queda mediria uma velocidade absurda (e uma punição enorme).
        auto = (data.time < 1e-6) & (info["t"] > 0)
        new_delay = jax.random.randint(k_d, (), 0, MAX_DELAY + 1) * int(self.randomize_obs)
        info["delay"] = jnp.where(auto, new_delay, info["delay"])
        rng, k_b = jax.random.split(rng)
        tensao, forca = self._bateria(k_b)
        info["tensao"] = jnp.where(auto, tensao, info["tensao"])
        info["forca"] = jnp.where(auto, forca, info["forca"])
        info["calor"] = jnp.where(auto, 0.0, info["calor"])
        info["imu_vies"] = jnp.where(auto, jax.random.normal(jax.random.fold_in(k_b, 7), (6,)) * acao.VARIACAO["imu_vies"], info["imu_vies"])
        for k, v0 in (("target", 0.0), ("last", 0.0), ("last2", 0.0), ("vel_f", 0.0), ("t", 0.0), ("push_until", -1.0), ("next_push", 3.0), ("next_cmd", 5.0)):
            info[k] = jnp.where(auto, v0, info[k])
        prev_torso, prev_feet = data.xpos[self.torso], data.geom_xpos[self.feet]
        applied = jnp.stack([a, info["last"], info["last2"]])[info["delay"]]  # servo com atraso
        target = info["target"] + FILTER * (applied - info["target"])
        ctrl = data.ctrl.at[self.act_ids].set(target * self.scale)

        # empurrão leve, de vez em quando
        t = info["t"]
        new_push = self.randomize_obs & (t >= info["next_push"])
        ang = jax.random.uniform(k_push, minval=0, maxval=2 * jnp.pi)
        f = jax.random.uniform(k_f, minval=1.0, maxval=4.0)
        push = jnp.where(new_push, jnp.array([f * jnp.cos(ang), f * jnp.sin(ang), 0.0]), info["push"])
        push_until = jnp.where(new_push, t + 0.1, info["push_until"])
        next_push = jnp.where(new_push, t + 2.0 + 3.0 * jax.random.uniform(k_push), info["next_push"])
        xfrc = data.xfrc_applied.at[self.torso, :3].set(jnp.where(t < push_until, push, 0.0))
        data = data.replace(ctrl=ctrl, xfrc_applied=xfrc)

        sys_ = self.sys

        def body(_, d):
            # servo real: o torque máximo cai com a velocidade e com a tensão da bateria
            lo, hi = servo_real.envelope(jnp, d.qvel[self.qvel_ids], info["tensao"], VAR, info["forca"])
            fr = sys_.actuator_forcerange.at[self.act_ids, 0].set(lo).at[self.act_ids, 1].set(hi)
            return mjx.step(sys_.replace(actuator_forcerange=fr), d)

        data = jax.lax.fori_loop(0, SUBSTEPS, body, data)
        t = t + self.dt
        cmd, next_cmd = self._new_cmd(k_cmd, t)
        cmd = jnp.where(t >= info["next_cmd"], cmd, info["cmd"])
        next_cmd = jnp.where(t >= info["next_cmd"], next_cmd, info["next_cmd"])

        R = data.xmat[self.torso]
        up = R[2, 2]
        z = data.xpos[self.torso][2]
        fell = (up < jnp.cos(jnp.deg2rad(40.0))) | (z < self.z0 - 0.07)
        v = (data.xpos[self.torso] - prev_torso) / self.dt
        fwd_dir = R[:, 1].at[2].set(0.0)
        fwd_dir = fwd_dir / (jnp.linalg.norm(fwd_dir) + 1e-9)
        right = jnp.array([fwd_dir[1], -fwd_dir[0], 0.0])
        fwd, lat = v @ fwd_dir, v @ right
        wz = data.cvel[self.torso, 2]

        vel_f = info["vel_f"] + VEL_EMA * (fwd - info["vel_f"])
        r_vel = 1.5 * jnp.exp(-((vel_f - cmd[0]) ** 2 + lat ** 2) / 0.0016) - 3.0 * jnp.abs(vel_f - cmd[0])
        r_yaw = 0.6 * jnp.exp(-((wz - cmd[2]) ** 2) / 0.1)
        ph = jnp.mod(info["phase0"] + t / GAIT_S, 1.0)
        feet = data.geom_xpos[self.feet]
        feet_v = (feet - prev_feet) / self.dt
        r_gait, slip = 0.0, 0.0
        standing = (jnp.abs(cmd[0]) < 0.01) & (jnp.abs(cmd[2]) < 0.05)
        for i, (lo, hi) in enumerate(SWING):
            h = feet[i, 2]
            down = h < FOOT_CONTACT_Z
            swing = (ph >= lo) & (ph < hi) & ~standing
            r_sw = 0.6 * jnp.clip(h - FOOT_CONTACT_Z, 0.0, CLEARANCE) / CLEARANCE - 0.4 * down
            r_st = jnp.where(down, 0.2, -0.2)
            r_gait = r_gait + jnp.where(swing, r_sw, r_st)
            slip = slip + jnp.where(~swing & down, feet_v[i, 0] ** 2 + feet_v[i, 1] ** 2, 0.0)
        qv = data.qvel[self.qvel_ids]
        perda = servo_real.perda(jnp, data.actuator_force[self.act_ids], VAR)
        calor_ema = info["calor"] + (self.dt / servo_real.CALOR_EMA_S) * (perda - info["calor"])
        custo_calor = servo_real.custo_calor(jnp, perda, calor_ema)
        side = data.qpos[self.qpos_ids][self.side_ids]
        r = (BONUS_VIVO + r_vel + r_yaw + r_gait - 2.0 * (1 - up) - 3.0 * jnp.abs(z - self.z0) - 40.0 * slip
             - 0.05 * jnp.sum((a - info["last"]) ** 2) - 0.0005 * jnp.sum(qv ** 2) - custo_calor
             - 1.0 * jnp.sum(side ** 2))
        w = data.cvel[self.torso, :3]
        r = r - 5.0 * v[2] ** 2 - 0.1 * (w[0] ** 2 + w[1] ** 2)  # sobe e desce, e balança
        feet_right = jnp.array([R[0, 0], R[1, 0]])
        feet_right = feet_right / (jnp.linalg.norm(feet_right) + 1e-9)
        sep = (feet[1, :2] - feet[0, :2]) @ feet_right
        lean = R[2, 0] ** 2 + R[2, 1] ** 2
        r = r - PESO_INCLINACAO * lean - 20.0 * jnp.maximum(FOOT_SEP_MIN - sep, 0.0)
        # pé plano quando apoiado, e parado sem abrir as pernas em "V" (iguais ao Mac)
        feet_rx = data.geom_xmat[self.feet][:, 2, 0]
        r = r - PESO_PE_INCLINADO * jnp.sum(jnp.where(feet[:, 2] < FOOT_CONTACT_Z, feet_rx ** 2, 0.0))
        r = r - standing * 20.0 * jnp.maximum(sep - FOOT_SEP_MAX_PARADO, 0.0)
        r = r - 0.02 * jnp.sum(jnp.maximum(jnp.abs(qv) - JVEL_SOFT, 0.0) ** 2)
        lifted = jnp.sum(feet[:, 2] >= FOOT_CONTACT_Z)
        r = r - standing * (2.0 * lifted + 0.05 * jnp.sum(qv ** 2))  # parado de verdade
        r = jnp.clip(r, -10.0, 10.0) - CUSTO_QUEDA * fell  # rede de segurança contra picos

        info.update(rng=rng, t=t, target=target, last=a, last2=info["last"], vel_f=vel_f, cmd=cmd, next_cmd=next_cmd, push=push,
                    push_until=push_until, next_push=next_push, prev_torso=data.xpos[self.torso], prev_feet=feet,
                    calor=calor_ema)
        obs = self._obs(data, info, k_obs)
        metrics = dict(state.metrics)  # os wrappers do Brax põem chaves próprias aqui
        metrics.update(fwd=fwd, cmd_fwd=cmd[0], quedas=fell.astype(jnp.float32), calor_w=jnp.sum(perda))
        return state.replace(pipeline_state=data, obs=obs, reward=r, done=fell.astype(jnp.float32),
                             metrics=metrics, info=info)


def randomization_fn(env: AndarMJX):
    """Atrito do chão, massa de cada corpo e rigidez dos servos, sorteados por robô (acao.VARIACAO)."""
    feet, torso, acts = env.feet, env.torso, env.act_ids

    def fn(sys, rng):
        @jax.vmap
        def one(key):
            k1, k2, k3 = jax.random.split(key, 3)
            V = acao.VARIACAO
            f = jax.random.uniform(k1, minval=V["atrito"][0], maxval=V["atrito"][1])  # porcelanato com poeira a borracha
            friction = sys.geom_friction.at[feet, 0].set(sys.geom_friction[feet, 0] * f)
            km = jax.random.uniform(k2, (sys.body_mass.shape[0],), minval=V["massa"][0], maxval=V["massa"][1])
            mass = sys.body_mass * km
            inertia = sys.body_inertia * km[:, None]
            kp = sys.actuator_gainprm[acts, 0] * jax.random.uniform(k3, (acts.shape[0],), minval=V["kp"][0], maxval=V["kp"][1])
            gain = sys.actuator_gainprm.at[acts, 0].set(kp)
            bias = sys.actuator_biasprm.at[acts, 1].set(-kp)
            return friction, mass, inertia, gain, bias

        friction, mass, inertia, gain, bias = one(rng)
        in_axes = jax.tree_util.tree_map(lambda x: None, sys)
        in_axes = in_axes.tree_replace({"geom_friction": 0, "body_mass": 0, "body_inertia": 0,
                                        "actuator_gainprm": 0, "actuator_biasprm": 0})
        sys = sys.tree_replace({"geom_friction": friction, "body_mass": mass, "body_inertia": inertia,
                                "actuator_gainprm": gain, "actuator_biasprm": bias})
        return sys, in_axes

    return fn
