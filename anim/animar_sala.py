"""Animação de prova de conceito: a Valentina num dia normal na sala.

    blender -b -P anim/sala.py -- --stills                    monta a sala (sala_<paleta>.blend)
    ../valentina/mac-tts/.venv/bin/python3 anim/gerar_falas.py             gera as falas
    blender -b -P anim/animar_sala.py                         renderiza os quadros
    blender -b -P anim/animar_sala.py -- --stills 100 900     só alguns quadros, para conferir
    python3 anim/montar_video.py                              mixa o som e monta o vídeo

Roteiro: carregando na base → acorda ("buen día") → levanta e anda até a frente do
sofá → cumprimenta, conta a agenda, fica curiosa, feliz → bateria baixa → volta para a
base, senta e carrega ("qué rico").

Tudo em metros e quadros (24 por segundo). Os pés ficam no chão por cinemática inversa;
um planejador de passos cuida de andar e virar. A luz da boca segue a energia de cada fala.
"""

from __future__ import annotations

import copy
import json
import math
import random
import sys
import wave
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

HERE = Path(__file__).resolve().parent
BODY = HERE.parent
P = json.loads((BODY / "params.json").read_text())
FPS = 24
random.seed(7)

sys.path.insert(0, str(HERE))
DOCK = (-1.25, -0.75)
STAGE = (0.35, 0.45)
PERSON = Vector((0.55, 1.12, 1.18))  # cabeça de quem está no sofá (câmera "sofa")


def argv() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []


def hex_rgba(h: str):
    h = h.lstrip("#")
    srgb = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    return (*[c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb], 1.0)


def rot(axis: str, deg: float) -> Quaternion:
    return Quaternion(Vector({"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1)}[axis]), math.radians(deg))


# ---------------------------------------------------------------- áudio


def load_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path)) as w:
        sr = w.getframerate()
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    return data, sr


def envelope(path: Path) -> np.ndarray:
    """Energia da fala por quadro, entre 0 e 1."""
    data, sr = load_wav(path)
    hop = sr // FPS
    frames = len(data) // hop + 1
    env = np.array([np.sqrt(np.mean(data[i * hop:(i + 1) * hop] ** 2)) if i * hop < len(data) else 0.0
                    for i in range(frames)])
    peak = env.max() or 1.0
    return np.clip(env / peak, 0, 1) ** 0.7


# ---------------------------------------------------------------- diretor


class Diretor:
    """Guarda o estado do droid e grava quadros-chave. Ângulos em graus, posições em metros."""

    def __init__(self, rig):
        self.rig = rig
        self.pb = rig.pose.bones
        self.f = 0
        self.keys: list[tuple[int, dict]] = []
        self.events: list[tuple[int, str, object]] = []  # (quadro, tipo, valor): humor, luz, fala, bipe, corte
        body = self.pb["body"].bone
        self.pivot = body.head_local.copy()
        self.coil = Vector((0, P["charging"]["coil"]["forward"], 0))
        self.feet_rest = {}
        for sd in ("L", "R"):
            m = self.pb[f"foot.{sd}"].bone.matrix_local
            self.feet_rest[sd] = (m.translation.copy(), m.to_quaternion())
        self.s = {
            "x": 0.0, "y": 0.0, "z": 0.0, "yaw": 0.0,
            "pescoco": 0.0, "cabeca": [0.0, 0.0, 0.0],
            "ant": {"L": [0.0, 8.0], "R": [0.0, 8.0]},
            "pe": {sd: {"x": 0.0, "y": 0.0, "z": 0.0, "yaw": 0.0} for sd in ("L", "R")},
        }
        for sd in ("L", "R"):
            self._home_foot(sd)

    # -- geometria
    def fwd(self, yaw=None) -> Vector:
        a = math.radians(self.s["yaw"] if yaw is None else yaw)
        return Vector((-math.sin(a), math.cos(a), 0))

    def home(self, sd: str, x: float, y: float, yaw: float) -> Vector:
        rest, _ = self.feet_rest[sd]
        off = rest - Vector((self.pivot.x, self.pivot.y, rest.z))
        p = Vector((x + self.pivot.x, y + self.pivot.y, 0)) + rot("Z", yaw) @ Vector((off.x, off.y, 0))
        return p

    def _home_foot(self, sd: str) -> None:
        p = self.home(sd, self.s["x"], self.s["y"], self.s["yaw"])
        self.s["pe"][sd].update(x=p.x, y=p.y, z=0.0, yaw=self.s["yaw"])

    def pose_for_coil_at(self, cx: float, cy: float, yaw: float) -> tuple[float, float]:
        """(x, y) do corpo para que a bobina fique sobre (cx, cy)."""
        d = rot("Z", yaw) @ Vector((self.coil.x - self.pivot.x, self.coil.y - self.pivot.y, 0))
        return cx - self.pivot.x - d.x, cy - self.pivot.y - d.y

    # -- gravação
    def key(self, frame: int | None = None) -> None:
        self.keys.append((self.f if frame is None else frame, copy.deepcopy(self.s)))

    def ev(self, kind: str, value, frame: int | None = None) -> None:
        self.events.append((self.f if frame is None else frame, kind, value))

    def to(self, frames: int, **mud) -> None:
        """Muda o estado e grava o quadro-chave `frames` depois do atual."""
        self.key()
        for k, v in mud.items():
            if k == "ant":
                for sd, val in v.items():
                    self.s["ant"][sd] = list(val)
            elif k == "cabeca":
                self.s["cabeca"] = list(v)
            else:
                self.s[k] = v
        self.f += frames
        self.key()

    def hold(self, frames: int) -> None:
        self.key()
        self.f += frames
        self.key()

    # -- passos
    def _step(self, sd: str, body_to: dict, foot_to: Vector, foot_yaw: float, T: int, lift=0.024) -> None:
        other = "R" if sd == "L" else "L"
        s0 = copy.deepcopy(self.s)
        st = self.s["pe"][other]
        cx = (s0["x"] + body_to["x"]) / 2
        cy = (s0["y"] + body_to["y"]) / 2
        # balanço para o lado do pé de apoio
        to_stance = Vector((st["x"] - (cx + self.pivot.x), st["y"] - (cy + self.pivot.y), 0))
        sway = to_stance.normalized() * 0.010 if to_stance.length > 1e-4 else Vector()
        self.key()
        self.s.update(x=cx + sway.x, y=cy + sway.y, z=0.0, yaw=(s0["yaw"] + body_to["yaw"]) / 2)
        pf = self.s["pe"][sd]
        mid = (Vector((pf["x"], pf["y"], 0)) + foot_to) / 2
        pf.update(x=mid.x, y=mid.y, z=lift, yaw=(pf["yaw"] + foot_yaw) / 2)
        side = 1 if sd == "L" else -1
        self.s["cabeca"][2] = 3 * side
        self.s["ant"] = {"L": [12, 8 + 5 * side], "R": [12, 8 - 5 * side]}
        self.f += T // 2
        self.key()
        self.s.update(x=body_to["x"], y=body_to["y"], z=-0.004, yaw=body_to["yaw"])
        pf.update(x=foot_to.x, y=foot_to.y, z=0.0, yaw=foot_yaw)
        self.s["cabeca"][2] = 0
        self.s["ant"] = {"L": [8, 8], "R": [8, 8]}
        self.f += T - T // 2
        self.key()
        self.ev("passo", sd, self.f - T // 2)

    def turn_to(self, yaw: float, per_step: float = 28.0, T: int = 11) -> None:
        delta = (yaw - self.s["yaw"] + 180) % 360 - 180
        n = max(1, math.ceil(abs(delta) / per_step))
        first = "L" if delta > 0 else "R"
        for i in range(n):
            new_yaw = self.s["yaw"] + delta / n
            sd = first if i % 2 == 0 else ("R" if first == "L" else "L")
            body = {"x": self.s["x"], "y": self.s["y"], "yaw": new_yaw}
            self._step(sd, body, self.home(sd, self.s["x"], self.s["y"], new_yaw), new_yaw, T, lift=0.018)
        other = "R" if sd == "L" else "L"
        self._step(other, {"x": self.s["x"], "y": self.s["y"], "yaw": self.s["yaw"]},
                   self.home(other, self.s["x"], self.s["y"], self.s["yaw"]), self.s["yaw"], T, lift=0.014)
        self.s["z"] = 0.0

    def walk_to(self, x: float, y: float, step: float = 0.07, T: int = 10) -> None:
        d = Vector((x - self.s["x"], y - self.s["y"], 0))
        if d.length < 0.01:
            return
        heading = math.degrees(math.atan2(-d.x, d.y))
        if abs((heading - self.s["yaw"] + 180) % 360 - 180) > 8:
            self.turn_to(heading)
        n = max(1, math.ceil(d.length / step))
        stepv = d / n
        start = Vector((self.s["x"], self.s["y"], 0))
        sd = "L"
        for i in range(n):
            b = start + stepv * (i + 1)
            lead = stepv / 2 if i < n - 1 else Vector()
            foot = self.home(sd, b.x, b.y, heading) + lead
            self._step(sd, {"x": b.x, "y": b.y, "yaw": heading}, foot, heading, T)
            sd = "R" if sd == "L" else "L"
        self._step(sd, {"x": self.s["x"], "y": self.s["y"], "yaw": heading},
                   self.home(sd, self.s["x"], self.s["y"], heading), heading, T, lift=0.014)
        self.s["z"] = 0.0

    # -- aplicação no Blender
    def apply(self, targets) -> None:
        pb = self.pb
        rest = {n: pb[n].bone.matrix_local.to_quaternion() for n in ("body", "neck", "head", "antenna.L", "antenna.R")}
        body_rest3 = pb["body"].bone.matrix_local.to_3x3().inverted()

        def local(name: str, q: Quaternion) -> Quaternion:
            return rest[name].inverted() @ q @ rest[name]

        for b in pb:
            b.rotation_mode = "QUATERNION"
        seen = {}
        for frame, s in sorted(self.keys, key=lambda k: k[0]):
            seen[frame] = s  # o último estado gravado num quadro vence
        for frame, s in sorted(seen.items()):
            pb["body"].location = body_rest3 @ Vector((s["x"], s["y"], s["z"]))
            pb["body"].rotation_quaternion = local("body", rot("Z", s["yaw"]))
            pb["neck"].rotation_quaternion = local("neck", rot("X", -s["pescoco"]))
            p, yw, rl = s["cabeca"]
            pb["head"].rotation_quaternion = local("head", rot("Z", -yw) @ rot("X", -p) @ rot("Y", rl))
            for sd, sx in (("L", -1), ("R", 1)):
                back, out = s["ant"][sd]
                pb[f"antenna.{sd}"].rotation_quaternion = local(f"antenna.{sd}", rot("Y", sx * out) @ rot("X", back))
                ft = s["pe"][sd]
                rest_t, rest_q = self.feet_rest[sd]
                q = rot("Z", ft["yaw"]) @ rest_q
                targets[sd].matrix_world = Matrix.Translation(Vector((ft["x"], ft["y"], rest_t.z + ft["z"]))) @ q.to_matrix().to_4x4()
                targets[sd].keyframe_insert("location", frame=frame)
                targets[sd].keyframe_insert("rotation_euler", frame=frame)
            pb["body"].keyframe_insert("location", frame=frame)
            for n in ("body", "neck", "head", "antenna.L", "antenna.R"):
                pb[n].keyframe_insert("rotation_quaternion", frame=frame)


def setup_ik(rig) -> dict:
    targets = {}
    for sd in ("L", "R"):
        foot = rig.pose.bones[f"foot.{sd}"]
        t = bpy.data.objects.new(f"Alvo do pe.{sd}", None)
        t.empty_display_size = 0.02
        bpy.context.scene.collection.objects.link(t)
        t.matrix_world = foot.bone.matrix_local.copy()
        t.rotation_mode = "XYZ"
        ik = rig.pose.bones[f"shin.{sd}"].constraints.new("IK")
        ik.target = t
        ik.chain_count = 2
        cr = foot.constraints.new("COPY_ROTATION")
        cr.target = t
        targets[sd] = t
    return targets


# ---------------------------------------------------------------- roteiro


def roteiro(d: Diretor) -> dict:
    dur = json.loads((HERE / "audio" / "duracoes.json").read_text())

    def fala(fid: str, gestos=None) -> None:
        """Toca a fala e anima a cabeça no ritmo dela."""
        n = int(round(dur[fid] * FPS))
        d.ev("fala", fid)
        d.ev("luz", "voz")
        env = envelope(HERE / "audio" / f"{fid}.wav")
        base = list(d.s["cabeca"])
        start = d.f
        for i in range(0, n, 4):
            e = float(env[min(i, len(env) - 1)])
            d.s["cabeca"] = [base[0] - 4 * e + random.uniform(-1, 1), base[1] + random.uniform(-2, 2), base[2]]
            d.s["ant"] = {"L": [d.s["ant"]["L"][0], 8 + 6 * e], "R": [d.s["ant"]["R"][0], 8 + 6 * e]}
            d.key(start + i)
        d.f = start + n
        d.s["cabeca"] = base
        d.key()
        d.ev("luz", "fixa")

    sit_yaw = math.degrees(math.atan2(-(STAGE[0] - DOCK[0]), STAGE[1] - DOCK[1]))
    sx, sy = d.pose_for_coil_at(DOCK[0], DOCK[1], sit_yaw)
    drop = -(P["body"]["bottom"] - 0.139)
    d.s.update(x=sx, y=sy, yaw=sit_yaw, z=drop, pescoco=10)
    d.s["cabeca"] = [12, 0, 0]
    d.s["ant"] = {"L": [-20, 22], "R": [-20, 22]}
    for sd in ("L", "R"):
        d._home_foot(sd)

    # 1. Carregando, dormindo
    d.ev("corte", "base")
    d.ev("humor", "piscando")
    d.ev("luz", "carga")
    d.hold(96)
    # 2. Acorda
    d.ev("corte", "chao_base")
    d.ev("humor", "neutra")
    d.ev("bipe", "acorda")
    d.ev("luz", "fixa")
    d.to(14, cabeca=[4, 0, 0], ant={"L": [0, 12], "R": [0, 12]})
    fala("01_bom_dia")
    d.to(18, pescoco=-12, cabeca=[-18, 0, 0], ant={"L": [35, 18], "R": [35, 18]})  # espreguiça
    d.hold(10)
    d.to(14, pescoco=0, cabeca=[0, 0, 0], ant={"L": [0, 8], "R": [0, 8]})
    # 3. Levanta (com antecipação)
    d.to(8, z=drop - 0.006)
    d.to(16, z=0.004)
    d.to(8, z=0.0)
    d.ev("bipe", "pronta")
    # 4. Anda até a frente do sofá
    d.ev("corte", "geral")
    d.walk_to(STAGE[0], STAGE[1])
    d.ev("corte", "chao")
    d.turn_to(0.0)
    # 5. Olha para quem está no sofá e cumprimenta
    d.ev("corte", "sofa")
    d.ev("humor", "feliz")
    d.ev("bipe", "oi")
    d.to(12, pescoco=-8, cabeca=[-22, 4, 0], ant={"L": [30, 16], "R": [30, 16]})
    d.to(6, z=-0.008)
    d.to(6, z=0.002)
    d.to(6, z=0.0)
    fala("02_hola")
    d.ev("humor", "neutra")
    d.to(8, cabeca=[-20, 0, 6])
    # 6. Agenda
    d.ev("corte", "chao")
    fala("03_agenda")
    d.to(10, cabeca=[-16, 0, 0])
    d.hold(10)
    # 7. Curiosa: algo na mesa
    d.ev("corte", "sofa")
    d.ev("humor", "curiosa")
    d.ev("bipe", "hm")
    d.to(8, cabeca=[-12, 0, 0])
    d.to(14, pescoco=6, cabeca=[-10, -28, 22], ant={"L": [-12, 4], "R": [-12, 4]})
    fala("04_curiosa")
    d.hold(12)
    # 8. Feliz
    d.ev("humor", "feliz")
    d.ev("bipe", "feliz")
    d.to(10, pescoco=-8, cabeca=[-22, 0, 4], ant={"L": [42, 22], "R": [42, 22]})
    for _ in range(3):
        d.to(6, z=-0.010)
        d.to(6, z=0.004, ant={"L": [46, 14], "R": [46, 14]})
        d.s["ant"] = {"L": [40, 26], "R": [40, 26]}
    d.to(6, z=0.0)
    fala("05_feliz")
    d.hold(18)
    # 9. Bateria baixa
    d.ev("corte", "chao")
    d.ev("humor", "triste")
    d.ev("luz", "fraca")
    d.ev("bipe", "fraca")
    d.to(36, pescoco=12, cabeca=[8, 0, -4], z=-0.010, ant={"L": [-35, 32], "R": [-35, 32]})
    fala("06_bateria")
    d.hold(10)
    d.to(12, pescoco=4, cabeca=[-8, 0, 0], z=0.0)
    d.ev("humor", "neutra")
    fala("07_vou_carregar")
    d.to(10, cabeca=[0, 0, 0], pescoco=0, ant={"L": [5, 10], "R": [5, 10]})
    # 10. Volta para a base
    d.ev("corte", "segue")
    # Chega por trás do poleiro e vira de frente para a sala antes de sentar, como um cachorro.
    rx, ry = d.pose_for_coil_at(DOCK[0], DOCK[1], sit_yaw)
    d.walk_to(rx, ry)
    d.ev("corte", "base")
    d.turn_to(sit_yaw)
    # 11. Senta e carrega
    d.to(10, z=-0.006, pescoco=6)
    d.to(28, z=drop, pescoco=10, cabeca=[10, 0, 0], ant={"L": [-10, 18], "R": [-10, 18]})
    d.ev("bipe", "encaixe")
    d.ev("luz", "carga")
    fala("08_que_rico")
    d.ev("humor", "piscando")
    d.to(24, cabeca=[14, 0, 0], ant={"L": [-22, 24], "R": [-22, 24]})
    d.hold(72)
    return {"fim": d.f}


# ---------------------------------------------------------------- cena


def follow_camera(d: Diretor, rig) -> bpy.types.Object:
    """Câmera que acompanha a caminhada, a meia altura, sempre olhando para o corpo."""
    cam = bpy.data.objects.new("Camera segue", bpy.data.cameras.new("Camera segue"))
    cam.data.lens = 32
    cam.data.dof.use_dof = True
    cam.data.dof.aperture_fstop = 4.0
    bpy.context.scene.collection.objects.link(cam)
    tr = cam.constraints.new("TRACK_TO")
    tr.target = rig
    tr.subtarget = "head"
    tr.track_axis = "TRACK_NEGATIVE_Z"
    tr.up_axis = "UP_Y"
    cam.data.dof.focus_object = rig
    cam.data.dof.focus_subtarget = "head" if hasattr(cam.data.dof, "focus_subtarget") else ""
    last = None
    for frame, s in sorted(d.keys, key=lambda k: k[0]):
        if last is not None and frame - last < 6:
            continue
        cam.location = (s["x"] + 0.75, s["y"] - 0.55, 0.45)
        cam.keyframe_insert("location", frame=frame)
        last = frame
    return cam


def handheld(cam: bpy.types.Object, amount: float = 0.004) -> None:
    """Um leve tremor de câmera na mão: o que separa filmagem de render."""
    if cam.animation_data is None or cam.animation_data.action is None:
        cam.keyframe_insert("location", frame=0)
    for fc in getattr(cam.animation_data.action, "fcurves", []):
        if fc.data_path == "location":
            m = fc.modifiers.new("NOISE")
            m.scale = 40
            m.strength = amount * 2
            m.phase = random.uniform(0, 100)


def setup_events(d: Diretor, scene) -> dict:
    cams = {
        "geral": bpy.data.objects["Camera geral"],
        "sofa": bpy.data.objects["Camera sofa"],
        "chao": bpy.data.objects["Camera chao"],
        "base": bpy.data.objects["Camera base"],
    }
    # Câmera baixa perto da base, para o acordar.
    cb = bpy.data.objects.new("Camera chao base", bpy.data.cameras.new("Camera chao base"))
    cb.data.lens = 32
    cb.location = (DOCK[0] + 0.95, DOCK[1] + 0.30, 0.30)
    dvec = Vector((DOCK[0], DOCK[1], 0.2)) - cb.location
    cb.rotation_mode = "QUATERNION"
    cb.rotation_quaternion = dvec.to_track_quat("-Z", "Y")
    cb.data.dof.use_dof = True
    cb.data.dof.aperture_fstop = 3.2
    cb.data.dof.focus_distance = dvec.length
    scene.collection.objects.link(cb)
    cams["chao_base"] = cb
    rig = bpy.data.objects["Droid_rig"]
    cams["segue"] = follow_camera(d, rig)
    # Câmera baixa na frente dela quando fala (ela olha para o sofá, +y): pega o rosto de 3/4.
    ch = cams["chao"]
    ch.location = (0.02, 1.0, 0.27)
    v = Vector((STAGE[0], STAGE[1], 0.27)) - ch.location
    ch.rotation_mode = "QUATERNION"
    ch.rotation_quaternion = v.to_track_quat("-Z", "Y")
    ch.data.lens = 35
    for name in ("sofa", "chao"):
        c = cams[name]
        c.data.dof.focus_object = rig
    for c in cams.values():
        handheld(c)
    scene.timeline_markers.clear()
    for frame, kind, value in sorted(d.events, key=lambda e: e[0]):
        if kind == "corte":
            mk = scene.timeline_markers.new(f"corte {value}", frame=frame)
            mk.camera = cams[value]
    scene.camera = cams["base"]
    return cams


def timeline(d: Diretor, kind: str):
    out = [(f, v) for f, k, v in sorted(d.events, key=lambda e: e[0]) if k == kind]
    return out


def make_handler(d: Diretor):
    humores = timeline(d, "humor")
    luzes = timeline(d, "luz")
    falas = timeline(d, "fala")
    envs = {fid: envelope(HERE / "audio" / f"{fid}.wav") for _, fid in falas}
    # Piscadas naturais a cada 3 a 6 s, fora do sono.
    piscadas = []
    f = 30
    while f < d.f:
        piscadas.append(f)
        f += random.randint(70, 140)

    def current(lst, frame, default):
        val = default
        for f0, v in lst:
            if f0 <= frame:
                val = v
            else:
                break
        return val

    def handler(scene, *_):
        fr = scene.frame_current
        humor = current(humores, fr, "neutra")
        if humor != "piscando" and any(p <= fr < p + 3 for p in piscadas):
            humor = "piscando"
        for sd in ("L", "R"):
            obj = bpy.data.objects.get(f"Olho.{sd}")
            mat = bpy.data.materials.get(f"Olho {humor} {sd}")
            if obj and mat:
                obj.data.materials[0] = mat
        modo = current(luzes, fr, "fixa")
        bsdf = bpy.data.materials["Luz"].node_tree.nodes["Principled BSDF"]
        cor, forca = P["moods"].get(humor if humor in P["moods"] else "neutra", P["moods"]["neutra"])["led"], 8.0
        if modo == "carga":
            cor = "#FFB04A"
            forca = 2.0 + 6.0 * (0.5 + 0.5 * math.sin(fr / FPS * 2 * math.pi / 2.5))
        elif modo == "fraca":
            cor = "#FF8A3D"
            forca = 3.0
        elif modo == "voz":
            f0, fid = current(falas, fr, (0, None)) if False else (None, None)
            for start, fid_ in falas:
                if start <= fr:
                    f0, fid = start, fid_
            if fid:
                env = envs[fid]
                i = fr - f0
                e = float(env[i]) if 0 <= i < len(env) else 0.0
                forca = 1.5 + 14.0 * e
        bsdf.inputs["Emission Color"].default_value = hex_rgba(cor)
        bsdf.inputs["Base Color"].default_value = hex_rgba(cor)
        bsdf.inputs["Emission Strength"].default_value = forca

    return handler


def main() -> None:
    a = argv()
    paleta = a[a.index("--paleta") + 1] if "--paleta" in a else "areia_laranja"
    bpy.ops.wm.open_mainfile(filepath=str(HERE / f"sala_{paleta}.blend"))
    scene = bpy.context.scene
    rig = bpy.data.objects["Droid_rig"]
    rig.location = (0, 0, 0)
    rig.rotation_euler = (0, 0, 0)
    targets = setup_ik(rig)
    d = Diretor(rig)
    info = roteiro(d)
    d.apply(targets)
    setup_events(d, scene)
    scene.frame_start, scene.frame_end = 0, info["fim"]
    scene.render.fps = FPS
    handler = make_handler(d)
    bpy.app.handlers.frame_change_pre.append(handler)
    (HERE / "eventos.json").write_text(json.dumps(
        {"fps": FPS, "fim": info["fim"], "eventos": [(f, k, v) for f, k, v in sorted(d.events, key=lambda e: e[0])]},
        ensure_ascii=False, indent=1) + "\n")
    out = BODY / "renders" / "sala"
    out.mkdir(parents=True, exist_ok=True)
    print(f"duração: {info['fim'] / FPS:.1f} s ({info['fim']} quadros)")

    if "--stills" in a:
        for fr in [int(x) for x in a[a.index("--stills") + 1:] if x.isdigit()]:
            scene.frame_set(fr)
            handler(scene)
            scene.render.filepath = str(out / f"anim_{fr:05d}.png")
            bpy.ops.render.render(write_still=True)
        return

    frames = out / f"quadros_{paleta}"
    frames.mkdir(exist_ok=True)
    scene.render.filepath = str(frames / "q_")
    scene.render.image_settings.file_format = "PNG"
    scene.render.use_overwrite = "--refazer" in a
    bpy.ops.wm.save_as_mainfile(filepath=str(HERE / f"animacao_{paleta}.blend"))
    bpy.ops.render.render(animation=True)
    print(f"quadros em: {frames}")


main()
