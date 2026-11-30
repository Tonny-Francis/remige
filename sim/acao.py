"""A ação do andar: quais juntas e quanto cada uma sai da pose de pé (em rad) com a ação ±1.

Fonte única para o treino no Mac (sim/treino/andar.py), na GPU (gpu/andar_mjx.py) e para
converter pesos treinados com outra escala (gpu/adaptar_pesos.py).
"""

LEGS = [f"{j}_{s}" for s in ("L", "R") for j in ("hip_yaw", "hip_roll", "hip_pitch", "knee", "ankle")]

# 29/11/2026 (revisão de engenharia): o quadril passava metade do tempo no limite da ação
# (±5,7° girando e ±8,6° abrindo). Agora ±11,5° e ±14,3°; a junta continua limitada pelo
# curso do desenho (abrir 10° para dentro e 20° para fora, girar ±25°).
SCALE = {"hip_yaw": 0.20, "hip_roll": 0.25, "hip_pitch": 0.50, "knee": 0.60, "ankle": 0.50}

# Escala usada até a rodada 5. Pesos sem "escala_acao" no meta foram treinados com ela.
SCALE_ATE_RODADA5 = {"hip_yaw": 0.10, "hip_roll": 0.15, "hip_pitch": 0.50, "knee": 0.60, "ankle": 0.50}


def vetor(escala: dict) -> list[float]:
    return [escala[n.rsplit("_", 1)[0]] for n in LEGS]


# Variações sorteadas a cada episódio de treino (Mac e MJX). Rodada 10 (30/11/2026): alinhadas
# com a prova de estresse (sim/prova.py), que cobrava coisas que o treino nunca via.
VARIACAO = {
    "atrito": (0.3, 1.5),        # multiplica o atrito do pé; prova: 0,4 a 1,5
    "massa": (0.8, 1.2),         # cada corpo, sorteado à parte; prova: ±20% no tronco
    "kp": (0.85, 1.15),          # rigidez de cada servo
    "imu_ruido": 0.04,           # desvio-padrão do ruído da IMU, a cada passo (era 0,02)
    "imu_vies": 0.02,            # desvio-padrão de um erro fixo da IMU, por episódio (novo)
    "juntas_ruido": 0.01745,     # 1° de erro na leitura de cada junta (novo)
}
