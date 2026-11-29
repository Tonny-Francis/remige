"""O que sofre quando o Rémige cai: o que bate, com que força, e o que as juntas aguentam.

    uv run --no-project --with mujoco --with numpy python -I sim/quedas.py

Parte de pé, leva um empurrão para 8 lados (3 forças cada) e mede o choque com o chão,
usando o formato das peças do render (casco convexo de cada pedaço). Compara três jeitos
de cair: servos firmes na pose, servos soltos quando percebe a queda, e um "encolher"
(pescoço e pernas mudam de pose, na velocidade do servo). Grava sim/quedas.json.

O que é confiável: o que bate primeiro, a velocidade da batida e o tempo para reagir.
O que é estimativa: forças e torques (dependem da dureza do contato, da inércia refletida
do servo e de peças que cedem), por isso saem com duas durezas e duas inércias.
"""

from __future__ import annotations

import json
import math
import struct
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

import mujoco
import numpy as np

HERE = Path(__file__).resolve().parent
MANIFESTO = json.loads((HERE / "malhas" / "manifesto.json").read_text())

DT = 0.0005
DETECTA = 25.0      # graus de inclinação em que o controle "percebe" a queda (andando: p99 18°)
VEL_SERVO = 4.7     # rad/s, STS3215 sem carga (catálogo, a medir)
TORQUE = 1.9        # N·m, trava do STS3215 a 7,4 V (catálogo)
# constante de tempo do contato: quanto menor, mais duro. A 2 m/s cede ~3 mm e ~8 mm.
DUREZA = {"duro": 0.004, "para_choque": 0.011}
# inércia do motor vista na saída da redução (1:345). Não medida: o modelo usa 0,005.
INERCIA = {"baixa": 0.005, "alta": 0.03}
INERCIA_MICRO = {"baixa": 0.0003, "alta": 0.002}  # o microservo (SCS0009) da inclinação da cabeça
JUNTAS = ("neck_pitch", "head_pitch", "head_roll", "head_yaw", "hip_pitch_L", "hip_roll_L",
          "hip_yaw_L", "knee_L", "ankle_L")
# juntas onde se mede o esforço na peça que segura (força e momento entre os dois corpos)
APOIOS = {"base do pescoço": "pescoco", "topo do pescoço": "acenar", "cabeça": "cabeca", "quadril": "pelve_yaw_L"}


def pedacos(path: Path) -> list[np.ndarray]:
    """Separa um STL binário nos pedaços soltos (vértices de cada um)."""
    raw = path.read_bytes()
    n = struct.unpack_from("<I", raw, 80)[0]
    ids: dict[tuple, int] = {}
    pai: list[int] = []

    def raiz(i: int) -> int:
        while pai[i] != i:
            pai[i] = pai[pai[i]]
            i = pai[i]
        return i

    for k in range(n):
        v = struct.unpack_from("<9f", raw, 84 + 50 * k + 12)
        tri = []
        for j in range(3):
            key = tuple(round(c, 5) for c in v[3 * j : 3 * j + 3])
            if key not in ids:
                ids[key] = len(pai)
                pai.append(len(pai))
            tri.append(ids[key])
        for b in tri[1:]:
            pai[raiz(b)] = raiz(tri[0])
    grupos: dict[int, list] = {}
    for key, i in ids.items():
        grupos.setdefault(raiz(i), []).append(key)
    out = []
    for g in grupos.values():
        a = np.array(g)
        if len(a) >= 4:
            s = np.linalg.svd(a - a.mean(0), compute_uv=False)
            if s[-1] > 5e-4:  # peça sem espessura não vira casco
                out.append(a)
    return out


def modelo(dureza: str, inercia: str) -> tuple[mujoco.MjModel, dict[str, str]]:
    """O modelo de treino com o corpo inteiro tocando o chão."""
    spec = mujoco.MjSpec.from_file(str(HERE / "remige_fisica.xml"))
    ref = mujoco.MjModel.from_xml_path(str(HERE / "remige_fisica.xml"))
    d = mujoco.MjData(ref)
    mujoco.mj_kinematics(ref, d)
    for pair in list(spec.pairs):  # sai a caixa do tronco; os pés continuam as caixas do treino
        if pair.geomname1 == "tronco" and pair.geomname2 == "chao":
            spec.delete(pair)
    material: dict[str, str] = {}
    tc = DUREZA[dureza]
    for i, e in enumerate(MANIFESTO):
        corpo = e["corpo"]
        if corpo.startswith("pe_"):
            continue
        for k, v in enumerate(pedacos(HERE / "malhas" / e["arquivo"])):
            nome = f"c{i}_{k}"
            local = v - d.xpos[ref.body(corpo).id]
            spec.add_mesh(name=nome, uservert=local.flatten().tolist())
            g = spec.body(corpo).add_geom(name=nome, type=mujoco.mjtGeom.mjGEOM_MESH, meshname=nome)
            g.contype, g.conaffinity, g.mass, g.group = 0, 1, 0.0, 2
            g.solref = [tc, 1.0]
            material[nome] = e["material"]
    chao = spec.geom("chao")
    chao.solref = [tc, 1.0]
    m = spec.compile()
    m.opt.timestep = DT
    for j in range(1, m.njnt):
        micro = m.joint(j).name == "head_roll"
        m.dof_armature[m.jnt_dofadr[j]] = (INERCIA_MICRO if micro else INERCIA)[inercia]
    return m, material


def inclinacao(d, torso: int) -> float:
    return math.degrees(math.acos(max(-1.0, min(1.0, d.xmat[torso][8]))))


def queda(args) -> dict:
    dureza, inercia, modo, pose, azim, empurrao, grava_pose = args
    m, material = _modelos[(dureza, inercia)]
    d = mujoco.MjData(m)
    torso, chao = m.body("tronco").id, m.geom("chao").id
    act = {m.actuator(i).name: i for i in range(m.nu)}
    jadr = {n: m.jnt_dofadr[m.joint(n).id] for n in JUNTAS}
    gain, bias, rng_f = m.actuator_gainprm.copy(), m.actuator_biasprm.copy(), m.actuator_forcerange.copy()
    mujoco.mj_forward(m, d)
    massa = float(m.body_subtreemass[torso])
    com0 = d.subtree_com[torso].copy()
    # 0° = para a frente (y), 90° = para a direita (x)
    direc = np.array([math.sin(math.radians(azim)), math.cos(math.radians(azim)), 0.0])
    alvo = np.zeros(m.nu)
    percebeu = None
    t_toque = None
    primeiro = None
    forca: dict[str, float] = {}
    forca_mat: dict[str, float] = {}
    engrenagem = {n: 0.0 for n in JUNTAS}
    apoio = {n: [0.0, 0.0] for n in APOIOS}
    cabeca_v = 0.0
    qvel_ant = d.qvel.copy()
    pre: dict[int, tuple] = {}
    for step in range(int(1.8 / DT)):
        t = step * DT
        d.xfrc_applied[torso, :3] = direc * massa * empurrao / 0.1 if 0.1 <= t < 0.2 else 0.0
        if percebeu is None and inclinacao(d, torso) > DETECTA:
            percebeu = t
        if percebeu is not None and t >= percebeu + 0.02:  # 20 ms de atraso até o servo
            if modo == "solto":
                m.actuator_gainprm[:, 0] = 0
                m.actuator_biasprm[:, 1:3] = 0
            elif modo == "encolher":
                quer = np.zeros(m.nu)
                for nome, graus in pose:
                    for n in ([nome] if nome in act else [f"{nome}_L", f"{nome}_R"]):
                        quer[act[n]] = math.radians(graus)
                alvo += np.clip(quer - alvo, -VEL_SERVO * DT, VEL_SERVO * DT)
        d.ctrl[:] = alvo
        # velocidade de cada corpo antes do passo (para a velocidade na batida)
        mujoco.mj_step(m, d)
        mujoco.mj_rnePostConstraint(m, d)
        por_corpo: dict[str, float] = {}
        por_mat: dict[str, float] = {}
        for c in range(d.ncon):
            con = d.contact[c]
            if chao not in (con.geom1, con.geom2):
                continue
            g = con.geom1 if con.geom2 == chao else con.geom2
            nome = m.geom(g).name
            corpo = m.body(m.geom_bodyid[g]).name
            if corpo.startswith("pe_"):
                continue
            f = np.zeros(6)
            mujoco.mj_contactForce(m, d, c, f)
            if f[0] <= 0:
                continue
            por_corpo[corpo] = por_corpo.get(corpo, 0) + f[0]
            mat = f"{corpo}: {material.get(nome, nome)}"
            por_mat[mat] = por_mat.get(mat, 0) + f[0]
            if primeiro is None:
                jac = np.zeros((3, m.nv))
                mujoco.mj_jac(m, d, jac, None, con.pos, m.geom_bodyid[g])
                primeiro = {"corpo": corpo, "peca": material.get(nome, nome),
                            "velocidade_m_s": round(float(-(jac @ qvel_ant)[2]), 2)}
                t_toque = t
        qvel_ant = d.qvel.copy()
        for k, v in por_corpo.items():
            forca[k] = max(forca.get(k, 0), v)
        for k, v in por_mat.items():
            forca_mat[k] = max(forca_mat.get(k, 0), v)
        if t < 0.25:
            continue
        for n, a in jadr.items():
            motor = d.qfrc_actuator[a]
            engrenagem[n] = max(engrenagem[n], abs(motor - m.dof_armature[a] * d.qacc[a]))
        for rot, corpo in APOIOS.items():
            b = m.body(corpo).id
            torque, f = d.cfrc_int[b][:3], d.cfrc_int[b][3:]
            junta = d.xanchor[m.body_jntadr[b]]
            momento = torque + np.cross(d.subtree_com[m.body_rootid[b]] - junta, f)
            apoio[rot][0] = max(apoio[rot][0], float(np.linalg.norm(f)))
            apoio[rot][1] = max(apoio[rot][1], float(np.linalg.norm(momento)))
    m.actuator_gainprm[:], m.actuator_biasprm[:], m.actuator_forcerange[:] = gain, bias, rng_f
    return {
        "dureza": dureza, "inercia": inercia, "modo": modo, "pose": pose, "azimute": azim, "empurrao_m_s": empurrao,
        "caiu": inclinacao(d, torso) > 45,
        "primeiro_toque": primeiro,
        "tempo_para_reagir_s": None if percebeu is None or t_toque is None else round(t_toque - percebeu, 3),
        "queda_do_centro_m": round(float(com0[2] - d.subtree_com[torso][2]), 3),
        "massa_kg": round(massa, 3),
        "forca_N": {k: round(v, 1) for k, v in forca.items()},
        "forca_por_peca_N": {k: round(v, 1) for k, v in forca_mat.items()},
        "engrenagem_Nm": {k: round(v, 2) for k, v in engrenagem.items()},
        "apoio_N_Nm": {k: [round(v[0], 1), round(v[1], 2)] for k, v in apoio.items()},
    }


_modelos: dict = {}


def _init() -> None:
    for dur, ine in product(DUREZA, INERCIA):
        _modelos[(dur, ine)] = modelo(dur, ine)


def lado(azim: int) -> str:
    return {0: "frente", 45: "frente-direita", 90: "direita", 135: "trás-direita", 180: "trás",
            225: "trás-esquerda", 270: "esquerda", 315: "frente-esquerda"}[azim]


def main() -> None:
    lados = range(0, 360, 45)
    forcas = (0.6, 0.9, 1.3)
    poses = []  # candidatas do "encolher": pescoço, cabeça e agachar
    pernas = {"em_pe": [], "agachado": [("hip_pitch", 30), ("knee", -65), ("ankle", 35)]}
    for np_, hp, (pn, pv) in product((-70, -35, 0, 35), (-25, 0, 35), pernas.items()):
        poses.append(tuple([("neck_pitch", np_), ("head_pitch", hp), *pv]))
    with ProcessPoolExecutor(initializer=_init) as ex:
        base = list(ex.map(queda, [(du, ine, modo, (), a, f, False) for du, ine, modo, a, f in
                                   product(DUREZA, INERCIA, ("firme", "solto"), lados, forcas)]))
        busca = list(ex.map(queda, [("duro", "alta", "encolher", p, a, 0.9, False) for p in poses for a in lados],
                            chunksize=4))

        def nota(r):  # menor é melhor: força na cabeça, depois torque no pescoço
            return r["forca_N"].get("cabeca", 0) + 10 * r["engrenagem_Nm"]["neck_pitch"]

        melhor = {a: min((r for r in busca if r["azimute"] == a), key=nota)["pose"] for a in lados}
        enc = list(ex.map(queda, [(du, ine, "encolher", melhor[a], a, f, False) for du, ine, a, f in
                                  product(DUREZA, INERCIA, lados, forcas)]))
    tudo = [r for r in base + enc if r["caiu"]]
    (HERE / "quedas.json").write_text(json.dumps(
        {"melhor_pose_por_lado": {lado(a): list(p) for a, p in melhor.items()}, "quedas": tudo}, ensure_ascii=False, indent=1) + "\n")

    def med(v):
        return float(np.median(v)) if v else 0.0

    def p90(v):
        return float(np.percentile(v, 90)) if v else 0.0

    print(f"massa {tudo[0]['massa_kg']} kg | quedas válidas {len(tudo)} de {len(base) + len(enc)}")
    for du, ine, modo in product(DUREZA, INERCIA, ("firme", "solto", "encolher")):
        rs = [r for r in tudo if (r["dureza"], r["inercia"], r["modo"]) == (du, ine, modo)]
        if not rs:
            continue
        cab = [r["forca_N"].get("cabeca", 0) for r in rs]
        print(f"\n== contato {du}, inércia {ine}, {modo} (n={len(rs)})")
        print(f"  cabeça bate em {100 * np.mean([c > 0 for c in cab]):.0f}% | força na cabeça med {med(cab):.0f} N, p90 {p90(cab):.0f} N"
              f" | tronco med {med([r['forca_N'].get('tronco', 0) for r in rs]):.0f} N")
        for n in JUNTAS:
            v = [r["engrenagem_Nm"][n] for r in rs]
            print(f"  engrenagem {n:<12} med {med(v):5.2f}  p90 {p90(v):5.2f} N·m  ({p90(v) / (0.22 if n == 'head_roll' else TORQUE):4.1f}x a trava)")
        for n in APOIOS:
            print(f"  peça {n:<17} força p90 {p90([r['apoio_N_Nm'][n][0] for r in rs]):5.0f} N | momento p90 {p90([r['apoio_N_Nm'][n][1] for r in rs]):5.1f} N·m")
    print("\n== por lado (contato duro, inércia alta, servos firmes)")
    for a in lados:
        rs = [r for r in tudo if (r["dureza"], r["inercia"], r["modo"], r["azimute"]) == ("duro", "alta", "firme", a)]
        if not rs:
            print(f"  {lado(a):<16} não caiu")
            continue
        prim = {}
        for r in rs:
            p = r["primeiro_toque"]
            prim.setdefault(f"{p['corpo']}: {p['peca']}", []).append(p["velocidade_m_s"])
        pecas: dict[str, list] = {}
        for r in rs:
            for k, v in r["forca_por_peca_N"].items():
                pecas.setdefault(k, []).append(v)
        top = sorted(((max(v), k) for k, v in pecas.items()), reverse=True)[:3]
        print(f"  {lado(a):<16} 1º toque " + "; ".join(f"{k} a {np.mean(v):.1f} m/s" for k, v in prim.items())
              + f" | reagir {med([r['tempo_para_reagir_s'] for r in rs if r['tempo_para_reagir_s'] is not None]):.2f} s"
              + " | mais força: " + ", ".join(f"{k} {v:.0f} N" for v, k in top))
        e = [r for r in tudo if (r["dureza"], r["inercia"], r["modo"], r["azimute"]) == ("duro", "alta", "encolher", a)]
        print(f"  {'':<16} encolhendo {dict(melhor[a])}: cabeça {med([r['forca_N'].get('cabeca', 0) for r in rs]):.0f} → "
              f"{med([r['forca_N'].get('cabeca', 0) for r in e]):.0f} N, pescoço {med([r['engrenagem_Nm']['neck_pitch'] for r in rs]):.1f} → "
              f"{med([r['engrenagem_Nm']['neck_pitch'] for r in e]):.1f} N·m")


if __name__ == "__main__":
    main()
