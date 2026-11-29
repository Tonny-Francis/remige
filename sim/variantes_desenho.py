"""Testes de desenho com a política atual e o servo real: o que muda se mudar o corpo?

    uv run --no-project --with mujoco --with gymnasium --with stable-baselines3 \
        python -I sim/variantes_desenho.py gpu/saida/rodada5/saida/politica_gpu.npz

Para cada variante gera o modelo (como o sim/gerar_mjcf.py, sem mexer no params.json) e mede:

1. Parado (sem política, juntas na pose de referência, 5 s): inclinação do tronco,
   torque e calor do joelho. Não depende da política: é do corpo.
2. Com a política: prova curta (sem perturbação e só com empurrões), servo 12 V.

A política foi treinada no corpo atual; numa variante ela não está adaptada. Por isso o
número 1 é o que decide o desenho, e o 2 só mostra se a política ainda se vira.
Grava sim/provas/variantes_desenho.json.
"""

from __future__ import annotations

import copy
import json
import math
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "treino"))

BASE = json.loads((ROOT / "params.json").read_text())

# nome: (mudança nas medidas da perna, deslocamento do centro de massa do tronco em m, frente +)
VARIANTES = {
    "atual": ({}, 0.0),
    "cm_tras_1cm": ({}, -0.01),
    "cm_tras_2cm": ({}, -0.02),
    "cm_frente_1cm": ({}, +0.01),
    "joelho_4,5cm": ({"knee_y": -0.045}, 0.0),
    "joelho_4,0cm": ({"knee_y": -0.040}, 0.0),
    "joelho_3,5cm": ({"knee_y": -0.035}, 0.0),
    "joelho_3,5cm_cm_tras_1cm": ({"knee_y": -0.035}, -0.01),
}


def gerar(perna: dict, pasta: Path) -> Path:
    """Roda o gerar_mjcf.py com medidas trocadas, escrevendo só numa pasta temporária."""
    src = (HERE / "gerar_mjcf.py").read_text()
    src = src[: src.rindex("main()")]  # não roda o main no exec
    ns: dict = {"__file__": str(HERE / "gerar_mjcf.py"), "__name__": "gerar_variante"}
    exec(compile(src, "gerar_mjcf.py", "exec"), ns)
    P = copy.deepcopy(BASE)
    if "knee_y" in perna:
        P["leg"]["knee"][0] = perna["knee_y"]
    pasta.mkdir(parents=True, exist_ok=True)
    ns["P"], ns["HERE"], ns["ROOT"] = P, pasta, pasta
    ns["visual"] = lambda xml: xml.replace("MALHAS_ASSET", "")
    ns["print"] = lambda *a, **k: None
    ns["main"]()
    return pasta / "remige_fisica.xml"


def montar(nome: str, pasta: Path):
    import andar
    import servo as servo_real

    perna, dcm = VARIANTES[nome]
    andar.MODEL = gerar(perna, pasta / nome)
    env = andar.Andar(seed=0, randomize=False, servo=None)
    env.m.body_ipos[env.torso][1] += dcm
    env.servos = servo_real.Servos(env.m, env.act_ids, env.qvel_ids, "12v", "3s", "nominal")
    return env


def parado(env) -> dict:
    import servo as servo_real

    env.fixed_cmd = np.zeros(3)
    env.reset(seed=0)
    env.d.qpos[env.qpos_ids] = 0.0
    import mujoco

    mujoco.mj_forward(env.m, env.d)
    tau, tilt = [], []
    for _ in range(250):  # 5 s, ação zero = pose de referência
        env.step(np.zeros(10))
        if env.t > 2.0:
            tau.append(env.d.actuator_force[env.act_ids].copy())
            tilt.append(env.tilt_deg())
    tau = np.abs(np.array(tau)).mean(axis=0)
    joelho = float(tau[[3, 8]].mean())
    perda = float(servo_real.perda(np, joelho, env.servos.v))
    return {"inclinacao_parado": float(np.mean(tilt)), "joelho_parado_nm": joelho, "joelho_parado_w": perda,
            "quadril_parado_nm": float(tau[[2, 7]].mean()), "tornozelo_parado_nm": float(tau[[4, 9]].mean())}


def rodar(args: tuple[str, str, int]) -> dict:
    nome, politica, n = args
    import prova
    from andar_treinar import load_policy

    with tempfile.TemporaryDirectory() as tmp:
        env = montar(nome, Path(tmp))
        out = {"variante": nome, **parado(env)}
        env = montar(nome, Path(tmp))
        prova._env, prova._pol = env, load_policy(Path(politica))
        prova.SERVO.update({"variante": "12v", "bateria": "3s", "carga": "nominal"})
        env.nominal = {k: getattr(env.m, k).copy() for k in
                       ("geom_friction", "body_mass", "actuator_gainprm", "actuator_biasprm", "actuator_forcerange")}
        normal = [prova.episodio((10 * c + k * 100000, c, ())) for c in range(len(prova.COMANDOS)) for k in range(n)]
        emp = [prova.episodio((7000 + 10 * c + k * 100000, c, ("empurrao",))) for c in range(len(prova.COMANDOS))
               for k in range(n)]
        r = prova.resumo(normal)
        joelho = max(r["por_junta"][j]["torque_eficaz_nm"] for j in ("knee_L", "knee_R"))
        out.update({
            "quedas_pct": r["quedas_pct"], "inclinacao_andando": r["tilt_med"], "inclinacao_max_p99": r["tilt_max_p99"],
            "erro_vel_cm_s": r["erro_vel_cm_s"], "joelho_andando_nm": joelho,
            "joelho_andando_w": float(max(r["por_junta"][j]["perda_w"] for j in ("knee_L", "knee_R"))),
            "joelho_no_limite_pct": 100 * max(r["por_junta"][j]["no_limite"] for j in ("knee_L", "knee_R")),
            "parado_levantadas_por_s": r["parado_levantadas_por_s"],
            "empurrao_quedas_pct": 100 * float(np.mean([e["caiu"] for e in emp])),
        })
        return out


def main() -> None:
    politica = str(Path(sys.argv[1]).resolve())
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 20
    with ProcessPoolExecutor(min(8, len(VARIANTES))) as ex:
        res = list(ex.map(rodar, [(v, politica, n) for v in VARIANTES]))
    cols = [("inclinacao_parado", "incl. parado °", 1), ("joelho_parado_nm", "joelho parado N·m", 3),
            ("joelho_parado_w", "W", 2), ("quedas_pct", "quedas %", 1), ("inclinacao_andando", "incl. andando °", 1),
            ("joelho_andando_nm", "joelho andando", 3), ("joelho_andando_w", "W", 2),
            ("joelho_no_limite_pct", "no limite %", 0), ("empurrao_quedas_pct", "empurrão %", 0)]
    print(f"\n{'variante':<26}" + "".join(f"{c[1]:>18}" for c in cols))
    for r in res:
        print(f"{r['variante']:<26}" + "".join(f"{r[k]:>18.{d}f}" for k, _, d in cols))
    out = HERE / "provas" / "variantes_desenho.json"
    out.write_text(json.dumps({"politica": sys.argv[1], "n_por_comando": n, "variantes": res},
                              ensure_ascii=False, indent=2) + "\n")
    print(f"\nsalvo em {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
