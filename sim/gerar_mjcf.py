"""Gera o modelo do MuJoCo (sim/remige.xml) a partir do params.json.

    uv run --no-project --with mujoco python -I sim/gerar_mjcf.py

O modelo é a base para treinar o andar: mesmas juntas, mesmos eixos e as massas das
peças reais (params.json → parts e servos). A forma é simplificada (caixas e cápsulas),
o que basta para a física; as malhas detalhadas ficam para o render.

Ângulo 0 em todas as juntas = a pose de referência do desenho (em pé, olhando em frente).
Os cursos das juntas são os do desenho (blender/curso_juntas.py), com alguns graus de folga.
Cada servo é um atuador de posição com o torque máximo do servo de verdade.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
P = json.loads((ROOT / "params.json").read_text())

# Servos (catálogo, a conferir): STS3215 7,4 V trava em ~19,5 kg·cm ≈ 1,9 N·m.
STS = {"mass": 0.055, "torque": 1.9, "half": (0.0175, 0.0226, 0.01235)}
SCS = {"mass": 0.010, "torque": 0.22, "half": (0.0115, 0.0061, 0.0113)}
KP = 12.0  # ganho de posição (N·m/rad), da ordem do usado nos bípedes de servo
JOINT = 'damping="0.08" armature="0.005" frictionloss="0.02"'


def f(*v: float) -> str:
    return " ".join(f"{x:.4f}" for x in v)


def part_mass(ids: set[str]) -> float:
    return sum(sp["massa_g"] for sp in P["parts"]["list"] if sp["id"] in ids) / 1000


def knee_spring() -> str:
    """Mola de assistência no joelho (params.json → leg.knee_spring), se houver.

    torque = −k · (q − ref); "torque_em_pe" é o que ela faz na pose de pé (q = 0), no sentido
    que segura o peso (o mesmo do servo parado)."""
    ks = P["leg"].get("knee_spring")
    if not ks:
        return ""
    k = ks["k"]
    ref_deg = math.degrees(-ks["torque_em_pe"] / k)  # o compilador lê ângulos em graus
    return f' stiffness="{k}" springref="{ref_deg:.2f}"'


def leg(sd: str, sx: int) -> str:
    L = P["leg"]
    HS = L["hip_stack"]
    x = sx * L["hip_x"]
    hip = (L["hip"][0], L["hip"][1])
    knee = (L["knee"][0], L["knee"][1])
    ankle = (L["ankle"][0], L["ankle"][1])
    yaw_y = hip[0] + HS["yaw_horn"][0]
    roll_z = hip[1] + HS["roll_horn"][1]
    S = STS["half"]
    sh = P["servo_model"]["shaft_from_end"]
    ln = P["servo_model"]["length"]
    foot = L["foot"]
    r_in, r_out = HS["roll_range"]
    yaw = HS["yaw_range"]
    # roll: + leva o pé para dentro (como no fit_check); no MuJoCo, eixo y com sinal do lado
    roll_lo, roll_hi = (-r_out, r_in) if sx > 0 else (-r_in, r_out)
    dy_hip, dz_hip = hip[0] - yaw_y, hip[1] - roll_z
    rel_knee = (knee[0] - hip[0], knee[1] - hip[1])
    rel_ankle = (ankle[0] - knee[0], ankle[1] - knee[1])
    return f"""
    <body name="pelve_yaw_{sd}" pos="{f(x, yaw_y, roll_z)}">
      <joint name="hip_yaw_{sd}" axis="0 0 1" range="{-yaw} {yaw}" {JOINT}/>
      <geom name="servo_roll_{sd}" type="box" size="{f(ln / 2, S[0], S[2])}" pos="{f(sx * (ln / 2 - sh), 0, 0)}" mass="{STS['mass'] + 0.013}" rgba="0.12 0.12 0.14 1"/>
      <body name="pelve_roll_{sd}">
        <joint name="hip_roll_{sd}" axis="0 {sx} 0" range="{roll_lo} {roll_hi}" {JOINT}/>
        <geom name="servo_pitch_{sd}" type="box" size="{f(*S)}" pos="{f(0, dy_hip - (ln / 2 - sh), dz_hip)}" mass="{STS['mass'] + 0.017}" rgba="0.12 0.12 0.14 1"/>
        <body name="coxa_{sd}" pos="{f(0, dy_hip, dz_hip)}">
          <joint name="hip_pitch_{sd}" axis="1 0 0" range="-64 120" {JOINT}/>
          <geom name="coxa_g_{sd}" type="capsule" fromto="{f(0, 0, 0, 0, *rel_knee)}" size="0.011" mass="0.02" rgba="0.85 0.6 0.4 1"/>
          <geom name="servo_joelho_{sd}" type="box" size="{f(*S)}" pos="{f(0, *rel_knee)}" mass="{STS['mass']}" rgba="0.12 0.12 0.14 1"/>
          <body name="canela_{sd}" pos="{f(0, *rel_knee)}">
            <joint name="knee_{sd}" axis="1 0 0" range="-120 78" {JOINT}{knee_spring()}/>
            <geom name="canela_g_{sd}" type="capsule" fromto="{f(0, 0, 0, 0, *rel_ankle)}" size="0.009" mass="0.015" rgba="0.5 0.5 0.55 1"/>
            <geom name="servo_tornozelo_{sd}" type="box" size="{f(*S)}" pos="{f(0, *rel_ankle)}" mass="{STS['mass']}" rgba="0.12 0.12 0.14 1"/>
            <body name="pe_{sd}" pos="{f(0, *rel_ankle)}">
              <joint name="ankle_{sd}" axis="1 0 0" range="-50 50" {JOINT}/>
              <geom name="pe_{sd}" type="box" size="{f(foot['width'] / 2, foot['length'] / 2, foot['height'] / 2)}" pos="{f(0, foot['forward'], foot['height'] / 2 - ankle[1])}" mass="0.03" friction="1.0 0.02 0.001" rgba="0.3 0.3 0.33 1"/>
            </body>
          </body>
        </body>
      </body>
    </body>"""


def head() -> str:
    N, H = P["neck"], P["head"]
    parts = {sp["id"]: sp for sp in P["parts"]["list"]}
    nb, nt = N["base"], N["top"]
    r = parts["servo_roll"]["center"]
    hc = H["center"]
    yaw = parts["servo_yaw"]
    sh = P["servo_model"]["shaft_from_end"]
    tilt = math.radians(H["tilt_deg"])
    shaft = (yaw["center"][1] + yaw["size"][1] / 2 - sh, -H["size"][2] / 2)
    yaw_at = (hc[0] + shaft[0] * math.cos(tilt) - shaft[1] * math.sin(tilt),
              hc[1] + shaft[0] * math.sin(tilt) + shaft[1] * math.cos(tilt))
    head_ids = {"olho_L", "olho_R", "camera", "esp_rosto", "servo_yaw", "ant_L", "ant_R",
                "mic_L", "mic_R", "falante_L", "falante_R", "amp"}
    head_mass = part_mass(head_ids) + 0.055  # + casca impressa
    w, ln, h = H["size"]
    return f"""
    <body name="pescoco" pos="{f(0, *nb)}">
      <joint name="neck_pitch" axis="1 0 0" range="-90 50" {JOINT}/>
      <geom type="capsule" fromto="{f(0, 0, 0, 0, nt[0] - nb[0], nt[1] - nb[1])}" size="0.016" mass="0.025" rgba="0.85 0.6 0.4 1"/>
      <geom name="servo_acenar" type="box" size="{f(*STS['half'])}" pos="{f(0, nt[0] - nb[0] - 0.011, nt[1] - nb[1])}" mass="{STS['mass']}" rgba="0.12 0.12 0.14 1"/>
      <body name="acenar" pos="{f(0, nt[0] - nb[0], nt[1] - nb[1])}">
        <joint name="head_pitch" axis="-1 0 0" range="-30 40" {JOINT}/>
        <geom type="box" size="0.02 0.015 0.003" pos="{f(0, r[1] - nt[0], r[2] - nt[1] - 0.008)}" mass="0.009" rgba="0.85 0.6 0.4 1"/>
        <body name="roll_cabeca" pos="{f(0, r[1] - nt[0], r[2] - nt[1])}">
          <joint name="head_roll" axis="0 1 0" range="-25 25" {JOINT}/>
          <geom type="box" size="{f(*SCS['half'])}" mass="{SCS['mass'] + 0.004}" rgba="0.12 0.12 0.14 1"/>
          <body name="cabeca" pos="{f(0, yaw_at[0] - r[1], yaw_at[1] - r[2])}">
            <joint name="head_yaw" axis="0 0 1" range="-60 60" {JOINT}/>
            <geom name="cabeca" type="box" size="{f(w / 2, ln / 2, h / 2)}" pos="{f(0, hc[0] - yaw_at[0], hc[1] - yaw_at[1])}" euler="{H['tilt_deg']} 0 0" mass="{head_mass:.4f}" rgba="0.85 0.6 0.4 1"/>
          </body>
        </body>
      </body>
    </body>"""


def massas(xml: str) -> str:
    """Massa, centro de massa e inércia de cada corpo a partir de fit/massas.json (blender/massas.py).

    Sem o arquivo, ficam as massas das formas simples. Com ele, cada corpo ganha um <inertial>
    explícito (o MuJoCo então ignora as massas das formas)."""
    path = ROOT / "fit" / "massas.json"
    if not path.exists():
        return xml
    import mujoco

    m = mujoco.MjModel.from_xml_string(xml.replace("MALHAS_ASSET", ""))
    d = mujoco.MjData(m)
    mujoco.mj_kinematics(m, d)
    corpos = json.loads(path.read_text())["corpos"]
    for nome, c in corpos.items():
        pos = [c["cm"][i] - d.xpos[m.body(nome).id][i] for i in range(3)]
        I = c["inercia"]
        tag = f'<body name="{nome}"'
        at = xml.index(tag)
        nl = xml.index("\n", at)
        indent = " " * (len(xml[xml.rindex("\n", 0, at) + 1:at]) + 2)
        line = (f'{indent}<inertial pos="{f(*pos)}" mass="{c["massa_kg"]:.4f}" '
                f'fullinertia="{I[0][0]:.3e} {I[1][1]:.3e} {I[2][2]:.3e} {I[0][1]:.3e} {I[0][2]:.3e} {I[1][2]:.3e}"/>')
        xml = xml[:nl + 1] + line + "\n" + xml[nl + 1:]
    return xml


def visual(xml: str) -> str:
    """Põe as malhas do render (sim/malhas, de blender/exportar_malhas.py) nos corpos.

    As malhas estão na pose de referência, em coordenadas do mundo; cada uma entra no seu
    corpo deslocada pela posição dele nessa pose (os corpos não têm rotação nela)."""
    man_path = HERE / "malhas" / "manifesto.json"
    if not man_path.exists():
        return xml.replace("MALHAS_ASSET", "")
    import mujoco

    m = mujoco.MjModel.from_xml_string(xml.replace("MALHAS_ASSET", ""))
    d = mujoco.MjData(m)
    mujoco.mj_kinematics(m, d)
    man = json.loads(man_path.read_text())
    assets = "".join(f'    <mesh name="v{i}" file="malhas/{e["arquivo"]}" inertia="shell"/>\n' for i, e in enumerate(man))
    xml = xml.replace("MALHAS_ASSET", assets)
    for i, e in enumerate(man):
        b = m.body(e["corpo"]).id
        pos = -d.xpos[b]
        geom = f'<geom class="visual" mesh="v{i}" pos="{f(*pos)}" rgba="{f(*e["rgba"])}"/>'
        tag = f'<body name="{e["corpo"]}"'
        at = xml.index(tag)
        end = xml.index(">", at) + 1
        nl = xml.index("\n", end)
        # depois da linha do joint (ou do próprio body, no tronco)
        nxt = xml.index("\n", nl + 1) if "<joint" in xml[nl:xml.index("\n", nl + 1)] or "<freejoint" in xml[nl:xml.index("\n", nl + 1)] else nl
        indent = " " * (len(xml[xml.rindex("\n", 0, at) + 1:at]) + 2)
        xml = xml[:nxt + 1] + indent + geom + "\n" + xml[nxt + 1:]
    return xml


def main() -> None:
    B = P["body"]
    secs = B["sections"]
    y0, y1 = min(s[0] for s in secs), max(s[0] for s in secs)
    z0 = B["bottom"]
    z1 = max(s[1] + s[3] for s in secs)
    hw = max(s[2] for s in secs)
    torso_ids = {"bateria", "carga", "carrier", "computador", "tof"}
    torso_mass = part_mass(torso_ids) + 2 * STS["mass"] + 0.15 + 0.015 + 0.04  # yaw do quadril, casca, bobina, cabos
    c = ((y0 + y1) / 2, (z0 + z1) / 2)
    joints = ["hip_yaw", "hip_roll", "hip_pitch", "knee", "ankle"]
    acts = []
    for sd in ("L", "R"):
        for j in joints:
            acts.append(f'    <position name="{j}_{sd}" joint="{j}_{sd}" kp="{KP}" forcerange="-{STS["torque"]} {STS["torque"]}" inheritrange="1"/>')
    for j in ("neck_pitch", "head_pitch", "head_yaw"):
        acts.append(f'    <position name="{j}" joint="{j}" kp="{KP / 2}" forcerange="-{STS["torque"]} {STS["torque"]}" inheritrange="1"/>')
    acts.append(f'    <position name="head_roll" joint="head_roll" kp="1.5" forcerange="-{SCS["torque"]} {SCS["torque"]}" inheritrange="1"/>')
    xml = f"""<!-- GERADO por sim/gerar_mjcf.py a partir do params.json. Não edite à mão. -->
<mujoco model="remige">
  <compiler angle="degree" autolimits="true"/>
  <option timestep="0.002" integrator="implicitfast"/>
  <default>
    <geom contype="0" conaffinity="0" condim="3" solref="0.005 1" group="3"/>
    <default class="visual">
      <geom type="mesh" contype="0" conaffinity="0" mass="0" density="0" group="1"/>
    </default>
    <default class="contato">
      <geom contype="1" conaffinity="1"/>
    </default>
  </default>
  <visual>
    <headlight ambient="0.45 0.45 0.45" diffuse="0.6 0.6 0.6"/>
    <global offwidth="1200" offheight="900"/>
  </visual>
  <asset>
    <texture name="chao" type="2d" builtin="checker" rgb1="0.82 0.82 0.84" rgb2="0.72 0.72 0.75" width="512" height="512"/>
    <material name="chao" texture="chao" texrepeat="20 20"/>
MALHAS_ASSET  </asset>
  <worldbody>
    <geom name="chao" type="plane" size="3 3 0.05" material="chao" contype="1" conaffinity="1" friction="1.0 0.02 0.001" group="0"/>
    <light pos="0.5 -0.5 1.5" dir="-0.3 0.3 -1" diffuse="0.6 0.6 0.6"/>
    <body name="tronco" pos="0 0 0">
      <freejoint name="raiz"/>
      <site name="imu" pos="{f(0, *c)}"/>
      <geom name="tronco" type="box" size="{f(hw, (y1 - y0) / 2, (z1 - z0) / 2)}" pos="{f(0, *c)}" mass="{torso_mass:.4f}" rgba="0.85 0.6 0.4 1"/>
{leg("L", -1)}
{leg("R", 1)}
{head()}
    </body>
  </worldbody>
  <contact>
    <!-- só os pés (e o tronco, se cair) tocam o chão; as pernas colidem entre si -->
    <pair geom1="pe_L" geom2="chao"/>
    <pair geom1="pe_R" geom2="chao"/>
    <pair geom1="tronco" geom2="chao"/>
    <!-- uma perna não atravessa a outra -->
    <pair geom1="pe_L" geom2="pe_R"/>
    <pair geom1="canela_g_L" geom2="canela_g_R"/>
    <pair geom1="coxa_g_L" geom2="coxa_g_R"/>
    <pair geom1="pe_L" geom2="canela_g_R"/>
    <pair geom1="pe_R" geom2="canela_g_L"/>
  </contact>
  <actuator>
{chr(10).join(acts)}
  </actuator>
  <sensor>
    <framequat name="orientacao" objtype="site" objname="imu"/>
    <gyro name="giro" site="imu"/>
    <accelerometer name="acel" site="imu"/>
  </sensor>
</mujoco>
"""
    xml = massas(xml)
    # Só física (sem as malhas do render): é o que o treino na GPU (MJX) usa.
    (HERE / "remige_fisica.xml").write_text(xml.replace("MALHAS_ASSET", ""))
    xml = visual(xml)
    out = HERE / "remige.xml"
    out.write_text(xml)
    print(f"{out.relative_to(ROOT)}")


main()
