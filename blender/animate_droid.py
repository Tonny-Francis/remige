"""Animação de referência do droid: todos os tipos de movimento, um depois do outro.

    blender -b -P blender/build_droid.py                       gera o droid_base.blend
    blender -b -P blender/animate_droid.py                     renderiza o vídeo
    blender -b -P blender/animate_droid.py -- --andar          caminhada (renders/andando_quadros)
    blender -b -P blender/animate_droid.py -- --stills 0 300   só alguns quadros, para conferir

Abre o droid_base.blend, põe cinemática inversa nas pernas (os pés ficam no chão
enquanto o corpo sobe, desce e balança), anima o esqueleto por quadros-chave e
troca olhos, luz e legenda a cada trecho. Saída: renders/animacao.mp4.

O roteiro está em ROTEIRO, em quadros (24 por segundo). Ângulos em graus e
deslocamentos em metros, com o mesmo significado dos humores do params.json.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Quaternion, Vector

HERE = Path(__file__).resolve().parent
BODY = HERE.parent
P = json.loads((BODY / "params.json").read_text())
FPS = 24


def hex_rgba(h: str) -> tuple[float, float, float, float]:
    h = h.lstrip("#")
    srgb = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]
    return (*lin, 1.0)


# ---------------------------------------------------------------- esqueleto


def setup_ik(rig) -> dict[str, bpy.types.Object]:
    """Alvos no chão para os tornozelos; o pé copia a rotação do alvo e fica deitado."""
    targets = {}
    for sd in ("L", "R"):
        foot = rig.pose.bones[f"foot.{sd}"]
        t = bpy.data.objects.new(f"Alvo do pe.{sd}", None)
        t.empty_display_size = 0.02
        bpy.context.scene.collection.objects.link(t)
        t.matrix_world = rig.matrix_world @ foot.bone.matrix_local
        ik = rig.pose.bones[f"shin.{sd}"].constraints.new("IK")
        ik.target = t
        ik.chain_count = 2
        cr = foot.constraints.new("COPY_ROTATION")
        cr.target = t
        targets[sd] = t
    return targets


# ---------------------------------------------------------------- roteiro

NEUTRO = {
    "corpo": (0.0, 0.0, 0.0),      # deslocamento do corpo no mundo: (lado, frente, altura)
    "pescoco": 0.0,                # + inclina para a frente
    "cabeca": (0.0, 0.0, 0.0),     # (abaixar, virar para a direita do droid, inclinar de lado)
    "antena.L": (0.0, 8.0),        # (para trás, para fora)
    "antena.R": (0.0, 8.0),
    "pe.L": (0.0, 0.0),            # (frente, altura) do pé
    "pe.R": (0.0, 0.0),
}

# (quadro, mudanças). Cada quadro-chave grava todos os canais, então o que não muda fica parado.
ROTEIRO: list[tuple[int, dict]] = []


def k(frame: int, **mudancas) -> None:
    ROTEIRO.append((frame, mudancas))


def antenas(back: float, out: float) -> dict:
    return {"antena.L": (back, out), "antena.R": (back, out)}


# Parada, respirando
k(0)
k(15, corpo=(0, 0, -0.003))
k(30, corpo=(0, 0, 0))
k(45, corpo=(0, 0, -0.003))
k(60, corpo=(0, 0, 0))
# Olhar em volta
k(72, cabeca=(0, 35, 0), **{"antena.L": (5, 4), "antena.R": (-5, 14)})
k(96, cabeca=(0, 35, 0))
k(110, cabeca=(-4, -35, 0), **{"antena.L": (-5, 14), "antena.R": (5, 4)})
k(132, cabeca=(-4, -35, 0))
k(150, cabeca=(0, 0, 0), **antenas(0, 8))
# Curiosa: antecipa olhando para cima e então inclina a cabeça
k(158, cabeca=(-6, 0, 0))
k(175, cabeca=(-2, 0, 24), pescoco=8, **antenas(-10, 4))
k(205, cabeca=(-2, 0, 26), pescoco=8)
k(220, cabeca=(0, 0, 0), pescoco=0, **antenas(0, 8))
# Feliz: agacha um pouco (antecipação) e quica, antenas para trás balançando
k(228, corpo=(0, 0, -0.012), cabeca=(-12, 0, 0), **antenas(40, 22))
k(236, corpo=(0, 0, 0.004), **antenas(45, 12))
k(244, corpo=(0, 0, -0.010), **antenas(38, 28))
k(252, corpo=(0, 0, 0.004), **antenas(45, 12))
k(260, corpo=(0, 0, -0.008), **antenas(38, 28))
k(270, corpo=(0, 0, 0), cabeca=(-8, 0, 6), **antenas(40, 20))
k(296, corpo=(0, 0, 0), cabeca=(0, 0, 0), **antenas(0, 8))
# Triste: devagar, tudo cai
k(340, corpo=(0, 0, -0.012), pescoco=14, cabeca=(10, 0, 0), **antenas(-40, 38))
k(372, corpo=(0, 0, -0.012), pescoco=14, cabeca=(12, 0, -4))
k(384, corpo=(0, 0, 0), pescoco=0, cabeca=(0, 0, 0), **antenas(0, 8))
# Susto: olha para o lado, volta de repente, recua
k(392, cabeca=(0, 30, 0))
k(402, cabeca=(0, 30, 0))
k(406, cabeca=(-10, 0, 0), pescoco=-12, corpo=(0, -0.006, 0.004), **antenas(55, 4))
k(424, cabeca=(-10, 0, 0), pescoco=-12, corpo=(0, -0.006, 0.004))
k(440, cabeca=(0, 0, 0), pescoco=0, corpo=(0, 0, 0), **antenas(0, 8))
# Sim
k(446, cabeca=(15, 0, 0))
k(454, cabeca=(-5, 0, 0))
k(462, cabeca=(15, 0, 0))
k(470, cabeca=(-5, 0, 0))
k(480, cabeca=(0, 0, 0))
# Não
k(488, cabeca=(0, 25, 0))
k(496, cabeca=(0, -25, 0))
k(504, cabeca=(0, 25, 0))
k(512, cabeca=(0, -25, 0))
k(524, cabeca=(0, 0, 0))
# Passos no lugar: passa o peso para uma perna e levanta a outra
for start in (530, 578):
    k(start + 6, corpo=(0.022, 0, -0.004))
    k(start + 12, **{"pe.L": (0.01, 0.028)})
    k(start + 20, **{"pe.L": (0.0, 0.0)})
    k(start + 24, corpo=(0, 0, 0))
    k(start + 30, corpo=(-0.022, 0, -0.004))
    k(start + 36, **{"pe.R": (0.01, 0.028)})
    k(start + 44, **{"pe.R": (0.0, 0.0)})
    k(start + 48, corpo=(0, 0, 0))
# Agachar e levantar
k(642, corpo=(0, 0, -0.045), pescoco=10, cabeca=(-8, 0, 0), **antenas(10, 14))
k(664, corpo=(0, 0, -0.045), pescoco=10, cabeca=(-8, 0, 0))
k(680, corpo=(0, 0, 0.006), pescoco=-4, cabeca=(0, 0, 0), **antenas(-5, 8))
k(690, corpo=(0, 0, 0), pescoco=0, **antenas(0, 8))
k(720)

# Trechos: (início, fim, legenda, humor dos olhos e da luz)
TRECHOS = [
    (0, 60, "Parada, respirando", "neutra"),
    (60, 150, "Olhar em volta", "neutra"),
    (150, 220, "Curiosa: inclinar a cabeça", "curiosa"),
    (220, 300, "Feliz: quicar e balançar as antenas", "feliz"),
    (300, 384, "Triste", "triste"),
    (384, 440, "Susto: olhar duas vezes", "surpresa"),
    (440, 482, "Sim", "neutra"),
    (482, 526, "Não", "neutra"),
    (526, 630, "Passos no lugar", "neutra"),
    (630, 721, "Agachar e levantar", "neutra"),
]
PISCADAS = [40, 120, 300, 470, 600, 712]


def roteiro_andar() -> tuple[int, list[tuple[int, float]]]:
    """Ciclo de caminhada: o pé de apoio fica parado enquanto o outro levanta e passa à frente.

    O corpo vai para o lado da perna de apoio e desce um pouco quando os dois pés estão
    no chão; a cabeça compensa o balanço e as antenas balançam atrasadas.
    Devolve o último quadro e a trilha (quadro, avanço do corpo) para a câmera seguir."""
    global TRECHOS, PISCADAS
    ROTEIRO.clear()
    passo, T, n = 0.055, 12, 12  # comprimento do passo (m), quadros por passo, número de passos
    pos = {"L": 0.0, "R": 0.0}
    k(0)
    k(18, corpo=(0, 0, -0.004))  # prepara, como quem vai sair andando
    f = 24
    trilha = [(24, 0.0)]
    for i in range(n):
        sw = "L" if i % 2 == 0 else "R"
        ap = "R" if sw == "L" else "L"
        lado = 1 if ap == "R" else -1  # o pé R fica em +x
        ultimo = i == n - 1
        alvo = pos[ap] if ultimo else pos[ap] + passo
        meio = (pos[sw] + alvo) / 2
        corpo_meio = (pos[ap] + meio) / 2
        k(f + T // 2, corpo=(0.012 * lado, corpo_meio, 0.0), cabeca=(0, 0, -3 * lado),
          **{f"pe.{sw}": (meio, 0.022)},
          **{"antena.L": (14, 8 + 6 * lado), "antena.R": (14, 8 - 6 * lado)})
        corpo_fim = (pos[ap] + alvo) / 2
        k(f + T, corpo=(0, corpo_fim, -0.004), cabeca=(0, 0, 0), **{f"pe.{sw}": (alvo, 0.0)},
          **{"antena.L": (8, 8), "antena.R": (8, 8)})
        pos[sw] = alvo
        f += T
        trilha.append((f, corpo_fim))
    fim_andar = f
    y = (pos["L"] + pos["R"]) / 2
    k(f + 10, corpo=(0, y + 0.004, 0.003), **{"antena.L": (-6, 10), "antena.R": (-6, 10)})  # passa do ponto
    k(f + 20, corpo=(0, y, 0), **{"antena.L": (0, 8), "antena.R": (0, 8)})
    # Para e olha para a câmera, feliz.
    k(f + 34, cabeca=(-8, 28, 6), **{"antena.L": (40, 22), "antena.R": (40, 22)})
    k(f + 40, corpo=(0, y, -0.008))
    k(f + 46, corpo=(0, y, 0.003))
    k(f + 72, cabeca=(-8, 28, 6))
    end = f + 80
    k(end)
    TRECHOS = [
        (0, 24, "Pronta para sair", "neutra"),
        (24, fim_andar, "Andando", "neutra"),
        (fim_andar, fim_andar + 22, "Parando", "neutra"),
        (fim_andar + 22, end + 1, "Olhando para você", "feliz"),
    ]
    PISCADAS = [10, 100, fim_andar + 14]
    return end, trilha


# ---------------------------------------------------------------- montagem


def local_rotation(rig, bone: str, q_world: Quaternion) -> Quaternion:
    """Converte um giro nos eixos do droid (x direita, y frente, z cima) para o espaço do osso."""
    rest = rig.pose.bones[bone].bone.matrix_local.to_quaternion()
    return rest.inverted() @ q_world @ rest


def rot(axis: str, degrees: float) -> Quaternion:
    return Quaternion(Vector({"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1)}[axis]), math.radians(degrees))


def build(rig, targets) -> None:
    pb = rig.pose.bones
    for b in pb:
        b.rotation_mode = "QUATERNION"
        b.rotation_quaternion = (1, 0, 0, 0)
        b.location = (0, 0, 0)
    bpy.context.view_layer.update()
    body_rest = pb["body"].bone.matrix_local.to_3x3().inverted()
    foot_base = {sd: t.location.copy() for sd, t in targets.items()}

    state = dict(NEUTRO)
    for frame, mud in sorted(ROTEIRO, key=lambda x: x[0]):
        state.update(mud)
        dx, dy, dz = state["corpo"]
        pb["body"].location = body_rest @ Vector((dx, dy, dz))
        # Pescoço: + inclina para a frente (o nariz desce).
        pb["neck"].rotation_quaternion = local_rotation(rig, "neck", rot("X", -state["pescoco"]))
        # Cabeça: abaixar (nariz desce), virar para a direita do droid, inclinar de lado.
        pitch, yaw, roll = state["cabeca"]
        q = rot("Z", -yaw) @ rot("X", -pitch) @ rot("Y", roll)
        pb["head"].rotation_quaternion = local_rotation(rig, "head", q)
        for sd, sx in (("L", -1), ("R", 1)):
            back, out = state[f"antena.{sd}"]
            # Para trás: a ponta vai para -y; para fora: para o lado da antena.
            q = rot("Y", sx * out) @ rot("X", back)
            pb[f"antenna.{sd}"].rotation_quaternion = local_rotation(rig, f"antenna.{sd}", q)
            fwd, up = state[f"pe.{sd}"]
            targets[sd].location = foot_base[sd] + Vector((0, fwd, up))
            targets[sd].keyframe_insert("location", frame=frame)
        pb["body"].keyframe_insert("location", frame=frame)
        for name in ("neck", "head", "antenna.L", "antenna.R"):
            pb[name].keyframe_insert("rotation_quaternion", frame=frame)


def trecho(frame: int) -> tuple[str, str]:
    for a, b, legenda, humor in TRECHOS:
        if a <= frame < b:
            return legenda, humor
    return TRECHOS[-1][2], TRECHOS[-1][3]


def on_frame(scene, *_):
    f = scene.frame_current
    legenda, humor = trecho(f)
    if any(p <= f < p + 3 for p in PISCADAS):
        humor = "piscando"
    for sd in ("L", "R"):
        eye = bpy.data.objects[f"Olho.{sd}"]
        eye.data.materials[0] = bpy.data.materials[f"Olho {humor} {sd}"]
    led = P["moods"][trecho(f)[1]]["led"]
    bsdf = bpy.data.materials["Luz"].node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Emission Color"].default_value = hex_rgba(led)
    bsdf.inputs["Base Color"].default_value = hex_rgba(led)
    scene.render.stamp_note_text = f"{legenda}   ·   {f / FPS:4.1f} s"


def setup_render(scene, end: int = 720, trilha: list[tuple[int, float]] | None = None) -> None:
    for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            scene.render.engine = eng
            break
        except TypeError:
            continue
    try:
        scene.eevee.taa_render_samples = 16
    except AttributeError:
        pass
    scene.render.resolution_x = scene.render.resolution_y = 800
    scene.render.fps = FPS
    scene.frame_start, scene.frame_end = 0, end
    scene.render.use_stamp = True
    for attr in ("use_stamp_date", "use_stamp_time", "use_stamp_render_time", "use_stamp_frame", "use_stamp_scene",
                 "use_stamp_camera", "use_stamp_lens", "use_stamp_filename", "use_stamp_marker",
                 "use_stamp_frame_range", "use_stamp_memory", "use_stamp_hostname", "use_stamp_sequencer_strip"):
        if hasattr(scene.render, attr):
            setattr(scene.render, attr, False)
    scene.render.use_stamp_note = True
    scene.render.stamp_font_size = 26
    scene.render.stamp_foreground = (1, 1, 1, 1)
    scene.render.stamp_background = (0.08, 0.09, 0.1, 0.75)

    cam = bpy.data.objects.new("Camera animacao", bpy.data.cameras.new("Camera animacao"))
    cam.data.lens = 55
    cam.location = (0.95, 0.95, 0.42)
    d = Vector((0, 0.02, 0.22)) - cam.location
    cam.rotation_mode = "QUATERNION"
    cam.rotation_quaternion = d.to_track_quat("-Z", "Y")
    scene.collection.objects.link(cam)
    scene.camera = cam
    if trilha:
        # Mesmo ângulo, acompanhando o avanço do corpo (devagar, sem solavanco).
        base = cam.location.copy()
        for frame, y in trilha:
            cam.location = base + Vector((0, y, 0))
            cam.keyframe_insert("location", frame=frame)
        for fc in getattr(cam.animation_data.action, "fcurves", []):
            for kp in fc.keyframe_points:
                kp.interpolation = "LINEAR"


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    bpy.ops.wm.open_mainfile(filepath=str(HERE / "droid_base.blend"))
    scene = bpy.context.scene
    rig = bpy.data.objects["Droid_rig"]
    targets = setup_ik(rig)
    andar = "--andar" in argv
    end, trilha = roteiro_andar() if andar else (720, None)
    build(rig, targets)
    setup_render(scene, end, trilha)
    bpy.app.handlers.frame_change_pre.append(on_frame)
    out = BODY / "renders"
    out.mkdir(exist_ok=True)

    if "--stills" in argv:
        frames = [int(x) for x in argv[argv.index("--stills") + 1 :] if x.lstrip("-").isdigit()]
        for f in frames:
            scene.frame_set(f)
            on_frame(scene)
            scene.render.filepath = str(out / f"anim_{f:04d}.png")
            bpy.ops.render.render(write_still=True)
        return

    nome = "andando" if andar else "animacao"
    frames_dir = out / f"{nome}_quadros"
    frames_dir.mkdir(exist_ok=True)
    for old in frames_dir.glob("*.png"):
        old.unlink()
    scene.render.filepath = str(frames_dir / "q_")
    scene.render.image_settings.file_format = "PNG"
    bpy.ops.render.render(animation=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(HERE / f"droid_{nome}.blend"))
    print(f"quadros em: {frames_dir}")


main()
