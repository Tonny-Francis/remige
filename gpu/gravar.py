"""Grava 16 robôs andando com a política atual, na física da GPU, para ver na página web.

Chamado a cada avaliação do treino. Salva gpu/saida/rollout.npz com a posição e a
orientação de cada corpo ao longo de 6 s (25 quadros por segundo).
"""

from __future__ import annotations

from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np

from andar_mjx import AndarMJX

N, STEPS, EVERY = 16, 300, 2
# (frente em m/s, giro): parado, devagar, rápido e virando
CMDS = [(0.0, 0.0), (0.05, 0.0), (0.10, 0.0), (0.15, 0.0), (0.08, 0.4), (0.08, -0.4), (0.12, 0.2), (0.12, -0.2)]


class Gravador:
    def __init__(self, out: Path):
        self.env = AndarMJX(randomize=False)
        self.out = out
        self.fn = None

    def _build(self, make_policy):
        env = self.env
        cmds = jnp.array([[f, 0.0, y] for f, y in (CMDS * 2)[:N]])

        def run(params, key):
            policy = make_policy(params, deterministic=True)
            s = jax.vmap(env.reset)(jax.random.split(key, N))
            info = dict(s.info)
            info.update(cmd=cmds, next_cmd=jnp.full((N,), 1e9))
            s = s.replace(info=info, obs=s.obs.at[:, 6:9].set(cmds * jnp.array([5.0, 5.0, 1.0])))

            def one(carry, k):
                s = carry
                a, _ = policy(s.obs, k)
                s = jax.vmap(env.step)(s, a)
                d = s.pipeline_state
                return s, (d.xpos, d.xquat, s.done)

            _, (pos, quat, done) = jax.lax.scan(one, s, jax.random.split(key, STEPS))
            return pos[::EVERY], quat[::EVERY], done[::EVERY]

        return jax.jit(run), np.asarray(cmds)

    def __call__(self, step, make_policy, params) -> None:
        if self.fn is None:
            self.fn, self.cmds = self._build(make_policy)
        pos, quat, done = self.fn(params, jax.random.PRNGKey(1))
        mj = self.env.mj
        names = [mj.body(i).name for i in range(mj.nbody)]
        tmp = self.out / "rollout_tmp.npz"
        np.savez_compressed(tmp, pos=np.asarray(pos, np.float32), quat=np.asarray(quat, np.float32),
                            done=np.asarray(done, np.float32), cmds=self.cmds, passos=int(step),
                            fps=50 / EVERY, corpos=np.array(names))
        tmp.replace(self.out / "rollout.npz")
