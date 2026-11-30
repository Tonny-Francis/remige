"""Vale trocar o servo de girar a cabeça (STS3215) por um microservo? O que essa junta pede.

    uv run --no-project --with mujoco --with gymnasium --with stable-baselines3 \\
        python -I sim/girar_cabeca.py gpu/saida/rodada9/politica_t50.npz

1. Andando com o roteiro de humores (divulgacao/blog_01/roteiro.json): torque do servo de
   girar, eficaz e de pico.
2. Peso fora do eixo: com a cabeça acenando e inclinada nos limites, o eixo de girar sai da
   vertical e o peso da cabeça puxa; torque para segurar parado.
3. Quedas (o estudo de sim/quedas.py, servos firmes): pico de torque na engrenagem do girar
   com o servo atual e com um microservo (inércia de micro, trava de 0,44 N·m, a do STS3032).

Grava sim/provas/girar_cabeca.json.
"""

from __future__ import annotations

import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

import mujoco
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "treino"))

MICRO_TRAVA = 0.44   # N·m, STS3032 a 6 V (lojas, ficha a conferir)
CABECA = ["neck_pitch", "head_pitch", "head_yaw", "head_roll"]


def andando(politica: str) -> dict:
    import andar
    from andar_treinar import load_policy

    rot = json.loads((ROOT / "divulgacao" / "blog_01" / "roteiro.json").read_text())
    sys.path.insert(0, str(ROOT / "divulgacao" / "blog_01"))
    from potencial_sim import no_tempo

    env = andar.Andar(seed=4, randomize=False)
    pol = load_policy(Path(politica))
    acts = [env.m.actuator(n).id for n in CABECA]
    yaw = env.m.actuator("head_yaw").id
    k = rot["chaves"]
    env.fixed_cmd = np.array([no_tempo(k, 0, "andar")[0], 0, no_tempo(k, 0, "andar")[1]])
    obs, _ = env.reset(seed=4)
    tau = []
    while env.t < rot["duracao"]:
        cmd = no_tempo(k, env.t, "andar")
        env.cmd, env.next_cmd = np.array([cmd[0], 0.0, cmd[1]]), 1e9
        env.d.ctrl[acts] = np.radians(no_tempo(k, env.t, "cabeca"))
        obs, _, done, _, _ = env.step(pol.predict(obs)[0])
        tau.append(float(env.d.actuator_force[yaw]))
        if done:
            break
    t = np.abs(np.array(tau))
    return {"eficaz_nm": float(np.sqrt(np.mean(t ** 2))), "p99_nm": float(np.percentile(t, 99)), "pico_nm": float(t.max())}


def peso_fora_do_eixo() -> dict:
    m = mujoco.MjModel.from_xml_path(str(HERE / "remige_fisica.xml"))
    d = mujoco.MjData(m)
    q = {n: m.jnt_qposadr[m.joint(n).id] for n in CABECA}
    dof = m.jnt_dofadr[m.joint("head_yaw").id]
    pior, onde = 0.0, None
    for npi, hp, hr, hy in product((-30, 0, 30), (-30, 0, 40), (-25, 0, 25), range(-60, 61, 15)):
        mujoco.mj_resetData(m, d)
        d.qpos[2] = 0.0  # tronco fixo no lugar (só interessa o peso da cabeça)
        for n, g in zip(CABECA, (npi, hp, hy, hr)):
            d.qpos[q[n]] = math.radians(g)
        mujoco.mj_forward(m, d)
        t = abs(float(d.qfrc_bias[dof]))  # torque da gravidade no eixo de girar
        if t > pior:
            pior, onde = t, {"pescoco": npi, "acenar": hp, "inclinar": hr, "girar": hy}
    return {"pior_nm": pior, "pose": onde}


def _modelo_micro(dureza: str, inercia: str):
    import quedas

    m, mat = quedas.modelo(dureza, inercia)
    j = m.joint("head_yaw").id
    m.dof_armature[m.jnt_dofadr[j]] = quedas.INERCIA_MICRO[inercia]
    a = m.actuator("head_yaw").id
    m.actuator_forcerange[a] = [-MICRO_TRAVA, MICRO_TRAVA]
    return m, mat


def _init(micro: bool) -> None:
    import quedas

    for du, ine in product(quedas.DUREZA, quedas.INERCIA):
        quedas._modelos[(du, ine)] = _modelo_micro(du, ine) if micro else quedas.modelo(du, ine)


def _queda(args):
    import quedas

    return quedas.queda(args)


def quedas_girar(micro: bool) -> dict:
    import quedas

    tarefas = [(du, ine, "firme", (), a, f, False) for du, ine, a, f in
               product(quedas.DUREZA, quedas.INERCIA, range(0, 360, 45), (0.6, 0.9, 1.3))]
    with ProcessPoolExecutor(initializer=_init, initargs=(micro,)) as ex:
        rs = [r for r in ex.map(_queda, tarefas, chunksize=2) if r["caiu"]]
    out = {}
    for du, ine in product(quedas.DUREZA, quedas.INERCIA):
        v = [r["engrenagem_Nm"]["head_yaw"] for r in rs if (r["dureza"], r["inercia"]) == (du, ine)]
        out[f"{du}/{ine}"] = {"n": len(v), "mediana_nm": float(np.median(v)), "p90_nm": float(np.percentile(v, 90)),
                              "max_nm": float(np.max(v))}
    return out


def main() -> None:
    res = {"andando": andando(sys.argv[1]), "peso_fora_do_eixo": peso_fora_do_eixo(),
           "quedas_sts3215": quedas_girar(False), "quedas_micro": quedas_girar(True),
           "travas_nm": {"STS3215 12 V (11,1 V)": 2.72, "STS3032 6 V": MICRO_TRAVA, "SCS0009 6 V": 0.226}}
    (HERE / "provas" / "girar_cabeca.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
