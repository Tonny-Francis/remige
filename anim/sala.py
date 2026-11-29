"""Sala de estar realista para a animação de prova de conceito da Valentina.

    blender -b -P anim/sala.py -- --stills          quadros de conferência da sala
    blender -b -P anim/sala.py -- --paleta grafite_amarelo --stills

Abre o droid gerado por build_droid.py (droid_base_<paleta>.blend), monta o cômodo
com móveis e texturas CC0 do Poly Haven (assets/polyhaven), luz do dia por uma
janela e uma luminária, a base de carga ("poleiro") e as câmeras. A animação usa
esta cena (anim/animar_sala.py).

Unidades em metros. O piso é z=0; a sala vai de x -2,1 a 2,1 e de y -2,0 a 2,0.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
BODY = HERE.parent
ASSETS = BODY / "assets" / "polyhaven"

ROOM = {"x": 2.1, "y": 2.0, "h": 2.6}
WINDOW = {"x": -0.2, "width": 1.6, "sill": 0.85, "top": 2.25}  # na parede do fundo (y = -2,0)
DOCK = {"at": (-1.25, -0.75), "yaw": 0.0}                       # poleiro de carga
STAGE = (0.35, 0.45)  # onde ela para e fala, de frente para o sofá (área livre entre mesa e poltrona)


def argv() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []


# ---------------------------------------------------------------- materiais


def pbr(name: str, folder: str, scale: float = 1.0, color_tint=None, solid=None) -> bpy.types.Material:
    """Material com cor, normal e rugosidade de uma textura do Poly Haven (1k)."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (scale, scale, scale)
    nt.links.new(coord.outputs["UV"], mapping.inputs["Vector"])
    base = ASSETS / folder

    def tex(file: str, non_color: bool):
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = bpy.data.images.load(str(base / file))
        if non_color:
            n.image.colorspace_settings.name = "Non-Color"
        nt.links.new(mapping.outputs["Vector"], n.inputs["Vector"])
        return n

    if solid is not None:
        bsdf.inputs["Base Color"].default_value = (*solid, 1.0)
        diff = None
    else:
        diff = tex("diff.jpg", False)
    if diff is None:
        pass
    elif color_tint:
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = 1.0
        mix.inputs["B"].default_value = (*color_tint, 1.0)
        nt.links.new(diff.outputs["Color"], mix.inputs["A"])
        nt.links.new(mix.outputs["Result"], bsdf.inputs["Base Color"])
    else:
        nt.links.new(diff.outputs["Color"], bsdf.inputs["Base Color"])
    rough = tex("rough.jpg", True)
    nt.links.new(rough.outputs["Color"], bsdf.inputs["Roughness"])
    nor = tex("nor.jpg", True)
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nmap.inputs["Strength"].default_value = 0.6
    nt.links.new(nor.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    return m


def flat(name: str, rgb, rough: float = 0.6, metal: float = 0.0, emit: float = 0.0) -> bpy.types.Material:
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if emit:
        b.inputs["Emission Color"].default_value = (*rgb, 1)
        b.inputs["Emission Strength"].default_value = emit
    return m


# ---------------------------------------------------------------- geometria


def coll(name: str) -> bpy.types.Collection:
    if name not in bpy.data.collections:
        c = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(c)
    return bpy.data.collections[name]


def put(obj: bpy.types.Object, where: str = "Sala") -> bpy.types.Object:
    for c in obj.users_collection:
        c.objects.unlink(obj)
    coll(where).objects.link(obj)
    return obj


def box(name: str, center, size, mat, uv_scale: float | None = None) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(size=1, location=center)
    o = bpy.context.object
    o.name = name
    o.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if uv_scale:
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.cube_project(cube_size=uv_scale)
        bpy.ops.object.mode_set(mode="OBJECT")
    o.data.materials.append(mat)
    return put(o)


def import_model(asset: str, at, yaw_deg: float = 0.0, scale: float = 1.0, on_z: float = 0.0) -> list[bpy.types.Object]:
    """Importa o glTF do Poly Haven, apoia a base em z=on_z e põe o centro em `at`."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(ASSETS / asset / "model.gltf"))
    new = [o for o in bpy.data.objects if o not in before]
    root = bpy.data.objects.new(f"{asset}", None)
    coll("Sala").objects.link(root)
    for o in new:
        put(o)
        if o.parent is None:
            o.parent = root
    bpy.context.view_layer.update()
    pts = [o.matrix_world @ Vector(c) for o in new if o.type == "MESH" for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    center = (lo + hi) / 2
    for o in new:
        if o.parent is root:
            o.location -= Vector((center.x, center.y, lo.z))
    root.scale = (scale, scale, scale)
    root.rotation_euler = (0, 0, math.radians(yaw_deg))
    root.location = (at[0], at[1], on_z)
    for o in new:
        if o.type == "MESH":
            o.visible_shadow = True
    return [root, *new]


# ---------------------------------------------------------------- sala


def build_room() -> None:
    R = ROOM
    piso = pbr("Piso de madeira", "wood_floor", scale=1.0)
    parede = pbr("Parede", "painted_plaster_wall", scale=1.0, color_tint=(1.0, 0.90, 0.78))
    tapete = pbr("Tapete", "fabric_pattern_07", scale=3.0, solid=(0.22, 0.16, 0.12))
    rodape = flat("Rodapé", (0.86, 0.84, 0.80), rough=0.5)
    teto = flat("Teto", (0.92, 0.91, 0.89), rough=0.9)
    vidro = flat("Vidro", (0.9, 0.95, 1.0), rough=0.02)
    vidro.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.06
    if hasattr(vidro, "surface_render_method"):
        vidro.surface_render_method = "BLENDED"
    caixilho = flat("Caixilho", (0.95, 0.95, 0.94), rough=0.4)
    cortina = flat("Cortina", (0.85, 0.80, 0.70), rough=0.95)

    t = 0.12  # espessura das paredes
    box("Piso", (0, 0, -0.01), (2 * R["x"], 2 * R["y"], 0.02), piso, uv_scale=1.2)
    box("Teto", (0, 0, R["h"] + 0.01), (2 * R["x"], 2 * R["y"], 0.02), teto)
    # Parede do fundo (y = -R) com o vão da janela.
    W = WINDOW
    wx0, wx1 = W["x"] - W["width"] / 2, W["x"] + W["width"] / 2
    y = -R["y"] - t / 2
    box("Parede fundo esquerda", ((-R["x"] + wx0) / 2, y, R["h"] / 2), (wx0 + R["x"], t, R["h"]), parede, 1.5)
    box("Parede fundo direita", ((wx1 + R["x"]) / 2, y, R["h"] / 2), (R["x"] - wx1, t, R["h"]), parede, 1.5)
    box("Parede sob a janela", (W["x"], y, W["sill"] / 2), (W["width"], t, W["sill"]), parede, 1.5)
    box("Parede sobre a janela", (W["x"], y, (W["top"] + R["h"]) / 2), (W["width"], t, R["h"] - W["top"]), parede, 1.5)
    box("Vidro", (W["x"], y, (W["sill"] + W["top"]) / 2), (W["width"], 0.01, W["top"] - W["sill"]), vidro)
    for i, fx in enumerate((wx0, W["x"], wx1)):
        box(f"Caixilho vertical {i}", (fx, y + 0.03, (W["sill"] + W["top"]) / 2), (0.05, 0.06, W["top"] - W["sill"]), caixilho)
    for i, fz in enumerate((W["sill"], W["top"])):
        box(f"Caixilho horizontal {i}", (W["x"], y + 0.03, fz), (W["width"] + 0.05, 0.08, 0.05), caixilho)
    for i, sx in enumerate((-1, 1)):
        box(f"Cortina {i}", (W["x"] + sx * (W["width"] / 2 + 0.22), -R["y"] + 0.06, (W["top"] + 0.15) / 2 + 0.05),
            (0.38, 0.05, W["top"] + 0.15), cortina)
    # Paredes laterais e a parede atrás de quem filma (fica fora de quadro, mas fecha a luz).
    box("Parede esquerda", (-R["x"] - t / 2, 0, R["h"] / 2), (t, 2 * R["y"], R["h"]), parede, 1.5)
    box("Parede direita", (R["x"] + t / 2, 0, R["h"] / 2), (t, 2 * R["y"], R["h"]), parede, 1.5)
    box("Parede frente", (0, R["y"] + t / 2, R["h"] / 2), (2 * R["x"], t, R["h"]), parede, 1.5)
    # Rodapés.
    for name, c, s in (("Rodapé fundo", (0, -R["y"] + 0.006, 0.05), (2 * R["x"], 0.012, 0.1)),
                       ("Rodapé esquerdo", (-R["x"] + 0.006, 0, 0.05), (0.012, 2 * R["y"], 0.1)),
                       ("Rodapé direito", (R["x"] - 0.006, 0, 0.05), (0.012, 2 * R["y"], 0.1))):
        box(name, c, s, rodape)
    # Tapete no meio.
    box("Tapete", (0.15, 0.45, 0.004), (2.2, 1.6, 0.008), tapete, uv_scale=0.8)


def furnish() -> None:
    R = ROOM
    import_model("sofa_03", (0.2, R["y"] - 0.45), yaw_deg=0)
    import_model("throw_pillows_01", (0.2, R["y"] - 0.45), yaw_deg=0, on_z=0.42)
    import_model("coffee_table_round_01", (-0.8, 0.9))
    import_model("ceramic_vase_01", (-0.75, 0.9), on_z=0.42)
    import_model("ArmChair_01", (1.55, 0.2), yaw_deg=110)
    import_model("wooden_bookshelf_worn", (R["x"] - 0.25, -0.9), yaw_deg=90)
    import_model("modern_wooden_cabinet", (-R["x"] + 0.28, 0.45), yaw_deg=-90)
    import_model("potted_plant_01", (-R["x"] + 0.35, -1.5))
    import_model("wicker_basket_01", (1.35, -1.55))
    import_model("hanging_picture_frame_01", (-R["x"] + 0.02, 0.45), yaw_deg=-90, on_z=1.35)
    import_model("wall_clock", (R["x"] - 0.03, 0.9), yaw_deg=90, on_z=1.75)
    import_model("modern_ceiling_lamp_01", (0.2, 0.6), on_z=R["h"] - 0.55)


def dock() -> None:
    """Poleiro de carga: haste fina entre os pés, bobina no topo na altura da barriga agachada."""
    x, y = DOCK["at"]
    base_mat = bpy.data.materials.get("Carcaca escura") or flat("Base", (0.3, 0.3, 0.3))
    accent = bpy.data.materials.get("Destaque") or flat("Destaque base", (0.9, 0.4, 0.2))
    metal = bpy.data.materials.get("Metal") or flat("Metal base", (0.25, 0.27, 0.3), metal=0.8)
    objs = []
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=0.14, depth=0.008, location=(x, y, 0.004))
    objs.append(bpy.context.object)
    objs[-1].data.materials.append(base_mat)
    bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.008, depth=0.145, location=(x, y, 0.0805))
    objs.append(bpy.context.object)
    objs[-1].data.materials.append(metal)
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=0.024, depth=0.006, location=(x, y, 0.156))
    objs.append(bpy.context.object)
    objs[-1].data.materials.append(accent)
    # Plaquinha com o marcador para a câmera, atrás da base.
    bpy.ops.mesh.primitive_cube_add(size=1, location=(x - 0.2, y, 0.09))
    sign = bpy.context.object
    sign.scale = (0.006, 0.08, 0.08)
    sign.data.materials.append(bpy.data.materials.get("Carcaca") or flat("Placa", (0.9, 0.9, 0.9)))
    objs.append(sign)
    for i, o in enumerate(objs):
        o.name = f"Poleiro {i}"
        put(o, "Base de carga")


def light() -> None:
    scene = bpy.context.scene
    world = bpy.data.worlds.new("Céu")
    world.use_nodes = True
    nt = world.node_tree
    sky = nt.nodes.new("ShaderNodeTexSky")
    for attr, val in (("sky_type", "NISHITA"), ("sun_elevation", math.radians(28)), ("sun_rotation", math.radians(200))):
        try:
            setattr(sky, attr, val)
        except (AttributeError, TypeError):
            pass
    nt.links.new(sky.outputs["Color"], nt.nodes["Background"].inputs["Color"])
    nt.nodes["Background"].inputs["Strength"].default_value = 0.35
    scene.world = world

    sun = bpy.data.lights.new("Sol", "SUN")
    sun.energy = 2.6
    sun.angle = math.radians(1.5)
    sun.color = (1.0, 0.95, 0.86)
    so = bpy.data.objects.new("Sol", sun)
    so.rotation_euler = (math.radians(62), 0, math.radians(200))
    put(so, "Luz")
    # Luz de área na janela: o "céu" que entra e preenche a sala.
    W = WINDOW
    win = bpy.data.lights.new("Janela", "AREA")
    win.shape = "RECTANGLE"
    win.size, win.size_y = W["width"], W["top"] - W["sill"]
    win.energy = 150
    win.color = (0.88, 0.93, 1.0)
    wo = bpy.data.objects.new("Janela", win)
    wo.location = (W["x"], -ROOM["y"] + 0.05, (W["sill"] + W["top"]) / 2)
    wo.rotation_euler = (math.radians(-90), 0, 0)
    put(wo, "Luz")
    # Luminária quente perto do sofá e um rebatimento suave.
    for name, loc, energy, color, size in (("Luminária", (0.15, 0.6, ROOM["h"] - 0.6), 60, (1.0, 0.82, 0.62), 0.3),
                                           ("Rebatimento", (0.0, 1.6, 1.6), 80, (1.0, 0.95, 0.9), 2.0)):
        l = bpy.data.lights.new(name, "AREA")
        l.energy, l.color, l.size = energy, color, size
        o = bpy.data.objects.new(name, l)
        o.location = loc
        o.rotation_euler = (0, 0, 0) if name == "Luminária" else (math.radians(-60), 0, 0)
        if name == "Luminária":
            o.rotation_euler = (math.radians(180), 0, 0)
        put(o, "Luz")


def render_settings(scene, res=(1280, 720)) -> None:
    for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            scene.render.engine = eng
            break
        except TypeError:
            continue
    scene.render.resolution_x, scene.render.resolution_y = res
    ee = scene.eevee
    for attr, val in (("taa_render_samples", 48), ("use_raytracing", True), ("use_shadows", True),
                      ("shadow_ray_count", 2), ("use_gtao", True), ("use_bloom", True)):
        if hasattr(ee, attr):
            try:
                setattr(ee, attr, val)
            except (AttributeError, TypeError):
                pass
    try:
        scene.view_settings.view_transform = "AgX"
    except TypeError:
        pass
    for look in ("AgX - Medium High Contrast", "Medium High Contrast"):
        try:
            scene.view_settings.look = look
            break
        except TypeError:
            continue
    scene.view_settings.exposure = -0.6
    scene.render.use_motion_blur = True


def camera(name: str, loc, target, lens=35.0, focus: str | None = None, fstop=4.0) -> bpy.types.Object:
    cam = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    cam.data.lens = lens
    cam.location = loc
    d = Vector(target) - Vector(loc)
    cam.rotation_mode = "QUATERNION"
    cam.rotation_quaternion = d.to_track_quat("-Z", "Y")
    cam.data.dof.use_dof = True
    cam.data.dof.aperture_fstop = fstop
    if focus and focus in bpy.data.objects:
        cam.data.dof.focus_object = bpy.data.objects[focus]
    else:
        cam.data.dof.focus_distance = (Vector(target) - Vector(loc)).length
    put(cam, "Câmeras")
    return cam


# Câmeras da animação: (posição, alvo, lente em mm).
CAMERAS = {
    "geral": ((1.35, -1.85, 1.55), (-0.35, 0.55, 0.25), 20),    # perto da janela: pega a sala, a base e o sofá
    "sofa": ((0.55, 1.12, 1.18), (0.35, 0.45, 0.22), 38),       # quem está sentado no sofá, inclinado à frente
    "chao": ((0.95, 0.95, 0.24), (0.35, 0.45, 0.24), 35),       # baixa, na altura dela
    "base": ((-0.55, -0.15, 0.45), (-1.25, -0.75, 0.15), 32),   # perto do poleiro de carga
}


def place_robot(x: float, y: float, yaw_deg: float) -> None:
    rig = bpy.data.objects["Droid_rig"]
    rig.location = (x, y, 0)
    rig.rotation_euler = (0, 0, math.radians(yaw_deg))


def open_scene(paleta: str) -> None:
    blend = BODY / "blender" / f"droid_base_{paleta}.blend"
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    # O estúdio do build (chão, luzes, câmeras, base antiga) sai; a sala entra no lugar.
    for o in list(coll("Estudio").objects):
        bpy.data.objects.remove(o, do_unlink=True)
    build_room()
    furnish()
    dock()
    light()
    render_settings(bpy.context.scene)


def main() -> None:
    a = argv()
    paleta = a[a.index("--paleta") + 1] if "--paleta" in a else "areia_laranja"
    open_scene(paleta)
    if "--stills" in a:
        out = BODY / "renders" / "sala"
        out.mkdir(parents=True, exist_ok=True)
        scene = bpy.context.scene
        place_robot(STAGE[0], STAGE[1], 0)
        shots = {name: (loc, tgt, lens) for name, (loc, tgt, lens) in CAMERAS.items()}
        for name, (loc, tgt, lens) in shots.items():
            scene.camera = camera(f"Camera {name}", loc, tgt, lens)
            scene.render.filepath = str(out / f"{name}.png")
            bpy.ops.render.render(write_still=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(HERE / f"sala_{paleta}.blend"))
        print(f"quadros em: {out}")


main()
