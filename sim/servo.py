"""Servo de verdade na simulação: o que a ficha do STS3215 diz que ele consegue fazer.

O atuador do MJCF é ideal (1,9 N·m em qualquer velocidade). Este módulo limita, a cada
passo da física, o torque de cada junta ao envelope de um motor CC com redução:

    torque máximo a favor do movimento = trava(V) · (1 − ω / ω0(V))

com trava e ω0 proporcionais à tensão que chega ao servo. A tensão é a da bateria menos a
queda na resistência interna do pack com a corrente de todos os servos. Também corta o
torque como o servo real: acima de 80% da trava por 2 s (proteção de sobrecarga) e acima da
tensão máxima da ficha (proteção de sobretensão, configuração de fábrica).

Calor: calcula a perda no cobre (I²R) de cada junta. A temperatura em regime sai de uma
resistência térmica ESTIMADA (medir no experimento E2 da revisão de engenharia).

Fontes (docs/revisao-engenharia.md):
- 7,4 V: ficha Feetech STS3215 A/0 (10/04/2020), [C].
- 12 V: página da Waveshare do ST3215 (30 kg·cm e 45 RPM a 12 V, 2,7 A travado, 200 mA sem
  carga, 6 a 12,6 V), [C]. Resistência do motor e torque nominal da versão 12 V não são
  publicados: estimados pela mesma proporção da versão 7,4 V, [E].
"""

from __future__ import annotations

from dataclasses import dataclass

import mujoco
import numpy as np

KGCM = 0.0980665
RPM = 2 * np.pi / 60


@dataclass(frozen=True)
class Variante:
    nome: str
    v_ref: float        # tensão de referência da ficha (V)
    trava: float        # torque de travamento em v_ref (N·m)
    w0: float           # velocidade sem carga em v_ref (rad/s)
    i_trava: float      # corrente travado em v_ref (A)
    i0: float           # corrente sem carga (A)
    nominal: float      # torque nominal em v_ref (N·m)
    v_max: float        # acima disto o servo se desliga (configuração de fábrica)
    v_min: float
    fonte: str

    @property
    def kt(self) -> float:          # N·m por A na saída
        return self.trava / self.i_trava

    @property
    def r_motor(self) -> float:     # Ω, do travamento (inclui driver)
        return self.v_ref / self.i_trava


VARIANTES = {
    "7v4": Variante("STS3215 7,4 V", 7.4, 19.5 * KGCM, 52 * RPM, 2.5, 0.15, 5 * KGCM, 7.4, 4.0,
                    "ficha Feetech A/0"),
    "12v": Variante("STS3215 12 V", 12.0, 30 * KGCM, 45 * RPM, 2.7, 0.20, 30 * KGCM * 5 / 19.5, 12.6, 6.0,
                    "Waveshare ST3215; nominal estimado"),
}

# Baterias: tensão em aberto por estado de carga e resistência interna do pack (estimada).
BATERIAS = {
    "2s": {"cheia": 8.4, "nominal": 7.4, "baixa": 7.0, "vazia": 6.0, "r_pack": 0.05},
    "3s": {"cheia": 12.6, "nominal": 11.1, "baixa": 10.5, "vazia": 9.0, "r_pack": 0.075},
}

# Treino: o que se sorteia a cada episódio e o custo do calor (iguais no Mac e no MJX).
TREINO = {"variante": "12v", "tensao": (10.5, 12.6), "forca": (0.70, 1.0), "tensao_fixa": 11.1}  # força: era 0,85 (a prova vai a 0,70)
CALOR_EMA_S = 2.0    # média móvel da perda no cobre, como uma inércia térmica curta
CALOR_LIMITE_W = 1.0  # por junta: 35 °C + 25 K/W × 1 W = 60 °C em regime [E]
PESO_CALOR = 0.07     # pontos por W de perda instantânea, somada nas juntas (0,05 até a 7; 0,10 na 8)
PESO_CALOR_EXCESSO = 1.0  # pontos por W da média acima do limite, por junta (0,5 até a 7; 1,5 na 8)
PESO_ASSIMETRIA = 0.3  # pontos por W de diferença de calor médio entre a junta esquerda e a direita
# (rodada 7: o joelho direito trabalhava 2,0 W e o esquerdo 1,3 W, andando reto)


def custo_calor(xp, perda, calor_ema):
    """Custo do calor de um passo: perda agora, média acima do limite e diferença entre as pernas.
    As juntas vêm na ordem de sim/acao.py (5 da perna esquerda, depois 5 da direita)."""
    excesso = xp.maximum(calor_ema - CALOR_LIMITE_W, 0.0)
    assimetria = xp.abs(calor_ema[:5] - calor_ema[5:])
    return (PESO_CALOR * xp.sum(perda) + PESO_CALOR_EXCESSO * xp.sum(excesso)
            + PESO_ASSIMETRIA * xp.sum(assimetria))


def envelope(xp, w, tensao, v: "Variante", forca=1.0):
    """(mínimo, máximo) de torque do servo na velocidade w. xp = numpy ou jax.numpy."""
    k = tensao / v.v_ref
    trava, w0 = v.trava * k * forca, v.w0 * k
    return xp.clip(trava * (-1 - w / w0), -trava, 0.0), xp.clip(trava * (1 - w / w0), 0.0, trava)


def perda(xp, tau, v: "Variante"):
    """Perda no cobre (W) de cada junta para o torque tau (N·m)."""
    i = xp.abs(tau) / v.kt + v.i0
    return i * i * v.r_motor


R_TERMICA = 25.0   # K/W, servo pequeno preso em plástico [E: medir em E2]
T_AMBIENTE = 35.0  # °C, dentro do robô andando [E]
T_CORTE = 70.0     # °C, proteção da ficha


class Servos:
    """Aplica o envelope do servo real aos atuadores indicados, a cada passo da física."""

    def __init__(self, m: mujoco.MjModel, act_ids, dof_ids, variante: str, bateria: str, carga: str):
        self.v = VARIANTES[variante]
        self.b = BATERIAS[bateria]
        self.v_aberto = self.b[carga]
        self.act = np.asarray(act_ids)
        self.dof = np.asarray(dof_ids)
        self.n = len(self.act)
        self.forca = np.ones(self.n)  # servo mais fraco que o da ficha (prova de estresse)
        self.reset()
        # a configuração de fábrica desliga o servo acima de v_max
        self.sobretensao = self.v_aberto > self.v.v_max + 1e-9

    def reset(self) -> None:
        self.tensao = self.v_aberto
        self.corrente = np.zeros(self.n)
        self.sobrecarga_s = np.zeros(self.n)
        self.desligado = np.zeros(self.n, bool)

    def aplicar(self, m: mujoco.MjModel, d: mujoco.MjData) -> None:
        """Chamar antes de cada mj_step."""
        v = self.v
        if self.sobretensao:
            m.actuator_forcerange[self.act] = 0.0
            return
        tensao = max(self.v_aberto - self.b["r_pack"] * float(self.corrente.sum()), 0.0)
        self.tensao = tensao
        lo, hi = envelope(np, d.qvel[self.dof], tensao, v, self.forca)
        trava = v.trava * tensao / v.v_ref * self.forca
        hi[self.desligado] = lo[self.desligado] = 0.0
        m.actuator_forcerange[self.act, 0] = lo
        m.actuator_forcerange[self.act, 1] = hi
        tau = np.abs(d.actuator_force[self.act])
        self.corrente = tau / v.kt + v.i0
        dt = m.opt.timestep
        self.sobrecarga_s = np.where(tau > 0.8 * trava, self.sobrecarga_s + dt, 0.0)
        self.desligado |= self.sobrecarga_s > 2.0

    def no_limite(self, d: mujoco.MjData) -> np.ndarray:
        """Juntas com o torque encostado no envelope (o servo não dá mais)."""
        f = d.actuator_force[self.act]
        lo, hi = self.lim_atual(d)
        return (f >= hi - 1e-3) & (hi > 1e-6) | (f <= lo + 1e-3) & (lo < -1e-6)

    def lim_atual(self, d: mujoco.MjData):
        return envelope(np, d.qvel[self.dof], self.tensao, self.v, self.forca)

    def sortear(self, rng: np.random.Generator) -> None:
        """Bateria e força do servo de um episódio de treino."""
        self.v_aberto = float(rng.uniform(*TREINO["tensao"]))
        self.forca = rng.uniform(*TREINO["forca"], self.n)
        self.sobretensao = self.v_aberto > self.v.v_max + 1e-9

    def perda_cobre(self, tau_rms: np.ndarray) -> np.ndarray:
        i = tau_rms / self.v.kt + self.v.i0
        return i ** 2 * self.v.r_motor

    def temperatura_regime(self, tau_rms: np.ndarray) -> np.ndarray:
        return T_AMBIENTE + R_TERMICA * self.perda_cobre(tau_rms)
