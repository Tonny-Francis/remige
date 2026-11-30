"""Monta o droid da Valentina no Blender a partir de params.json.

    blender -b -P blender/build_droid.py                 gera o .blend
    blender -b -P blender/build_droid.py -- --render     gera e renderiza

Saídas:
  blender/droid_base.blend   GERADO: é reescrito a cada execução.
                                  Para ajustar à mão, salve com outro nome.
  renders/*.png              frente, lado, 3/4, inclinando e com braços

Cada parte do corpo é filha de um osso do esqueleto ("Droid_rig"). Os ossos
têm o nome das juntas de servo do params.json, então posar no Blender mostra
o que os servos conseguem fazer.

Eixos do droid: x para a direita dele, y para a frente, z para cima (metros).
No params, pontos [frente, altura] ficam no plano do meio.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
BODY = HERE.parent
P = json.loads((BODY / "params.json").read_text())


def hex_rgba(h: str) -> tuple[float, float, float, float]:
    h = h.lstrip("#")
    srgb = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]
    return (*lin, 1.0)


def fz(p2: list[float], x: float = 0.0) -> Vector:
    """[frente, altura] -> Vector(x, y, z)."""
    return Vector((x, p2[0], p2[1]))


# ---------------------------------------------------------------- cena


def reset() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for c in (bpy.data.collections.new("Droid"), bpy.data.collections.new("Estudio")):
        bpy.context.scene.collection.children.link(c)


def coll(name: str) -> bpy.types.Collection:
    return bpy.data.collections[name]


def link(obj: bpy.types.Object, where: str = "Droid") -> bpy.types.Object:
    for c in obj.users_collection:
        c.objects.unlink(obj)
    coll(where).objects.link(obj)
    return obj


def material(name: str, color: str, *, rough: float = 0.5, metal: float = 0.0) -> bpy.types.Material:
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = hex_rgba(color)
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metal
    return m


def emissive(name: str, color: str, strength: float) -> bpy.types.Material:
    m = material(name, color)
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Emission Color"].default_value = hex_rgba(color)
    bsdf.inputs["Emission Strength"].default_value = strength
    return m


def eye_image(name: str, eye: dict, inner_left: bool, scale: float) -> bpy.types.Image:
    """Um olho com as pálpebras do firmware (lib/face): de cima (altura e inclinação) e de baixo (curva).

    `inner_left` diz de que lado da imagem fica o canto de dentro (perto do outro olho)."""
    size = 256
    img = bpy.data.images.new(name, size, size)
    face = list(hex_rgba(P["colors"]["face"])[:3])
    px = [0.0] * (size * size * 4)
    w, h, r = 0.46 * scale, 0.62 * scale, 0.16 * scale
    cx, cy = 0.5, 0.52
    top, bottom = cy + h / 2, cy - h / 2
    base = top - eye.get("lid_top", 0) * h
    d = eye.get("tilt", 0) * h * 0.35  # + = canto de dentro mais baixo (bravo); - = de fora (triste)
    y_in, y_out = base - d, base + d
    lb = eye.get("lid_bottom", 0)
    R = w * 0.75
    lcy = bottom - R + lb * h
    for j in range(size):
        y = (j + 0.5) / size  # a imagem do Blender começa embaixo: y cresce para cima
        for i in range(size):
            x = (i + 0.5) / size
            dx = max(abs(x - cx) - (w / 2 - r), 0)
            dy = max(abs(y - cy) - (h / 2 - r), 0)
            on = dx * dx + dy * dy <= r * r
            if on:
                tpos = (x - (cx - w / 2)) / w  # 0 na borda esquerda do olho, 1 na direita
                t_in = 1 - tpos if inner_left else tpos
                if y > y_out + (y_in - y_out) * t_in:
                    on = False
                elif lb > 0.01 and (x - cx) ** 2 + (y - lcy) ** 2 < R * R:
                    on = False
            k = (j * size + i) * 4
            px[k : k + 4] = [*face, 1.0] if on else [0.0, 0.0, 0.0, 1.0]
    img.pixels = px
    img.pack()
    return img


def screen_material(name: str, img: bpy.types.Image) -> bpy.types.Material:
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Emission Color"])
    bsdf.inputs["Emission Strength"].default_value = 2.5
    bsdf.inputs["Roughness"].default_value = 0.15
    return m


def mood_eye_materials() -> dict[str, dict[str, bpy.types.Material]]:
    """{humor: {"L": material, "R": material}} para todos os humores do params."""
    out: dict[str, dict[str, bpy.types.Material]] = {}
    for mood, spec in P["moods"].items():
        if mood.startswith("_"):
            continue
        eye = spec["eye"]
        asym = eye.get("asym", 0)
        out[mood] = {}
        for side in ("L", "R"):
            # Visto de frente, o olho L do droid fica à direita do observador: o canto de
            # dentro dele aparece à esquerda da imagem.
            scale = eye.get("scale", 1) * ((1 - asym) if side == "L" else (1 + asym))
            img = eye_image(f"olho {mood} {side}", eye, inner_left=(side == "L"), scale=scale)
            mat = screen_material(f"Olho {mood} {side}", img)
            mat.use_fake_user = True  # sem uso na cena, o Blender o descartaria ao salvar; a animação precisa dele
            out[mood][side] = mat
    return out


def glass(name: str) -> bpy.types.Material:
    """Lente quase transparente: deixa a tela aparecer e só acrescenta o brilho do reflexo."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (1, 1, 1, 1)
    bsdf.inputs["Roughness"].default_value = 0.02
    bsdf.inputs["Alpha"].default_value = 0.12
    if hasattr(m, "surface_render_method"):
        m.surface_render_method = "BLENDED"
    elif hasattr(m, "blend_method"):
        m.blend_method = "BLEND"
    return m


# ---------------------------------------------------------------- formas


def smooth(obj: bpy.types.Object) -> bpy.types.Object:
    for poly in obj.data.polygons:
        poly.use_smooth = True
    return obj


def ellipsoid(name: str, center: Vector, radii, mat) -> bpy.types.Object:
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=40, radius=1, location=center)
    o = bpy.context.object
    o.name = name
    o.scale = tuple(radii)
    o.data.materials.append(mat)
    return link(smooth(o))


def ball(name: str, center: Vector, r: float, mat) -> bpy.types.Object:
    return ellipsoid(name, center, (r, r, r), mat)


def orient(o: bpy.types.Object, a: Vector, b: Vector) -> None:
    d = b - a
    o.location = (a + b) / 2
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = d.to_track_quat("Z", "Y")


def rod(name: str, a: Vector, b: Vector, r: float, mat) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cylinder_add(vertices=40, radius=r, depth=(b - a).length)
    o = bpy.context.object
    o.name = name
    orient(o, a, b)
    o.data.materials.append(mat)
    bev = o.modifiers.new("chanfro", "BEVEL")
    bev.width, bev.segments = min(r * 0.3, 0.002), 3
    return link(smooth(o))


def capsule(name: str, a: Vector, b: Vector, r: float, mat) -> list[bpy.types.Object]:
    """Tubo com pontas redondas: um segmento de carcaça (pescoço)."""
    return [rod(name, a, b, r, mat), ball(f"{name} a", a, r, mat), ball(f"{name} b", b, r, mat)]


def block(name: str, a: Vector, b: Vector, size, mat, bevel: float = 0.004) -> bpy.types.Object:
    """Caixa arredondada de a até b, com seção `size`."""
    bpy.ops.mesh.primitive_cube_add(size=1)
    o = bpy.context.object
    o.name = name
    o.scale = (size[0], size[1], (b - a).length)
    orient(o, a, b)
    o.data.materials.append(mat)
    bev = o.modifiers.new("chanfro", "BEVEL")
    bev.width, bev.segments = bevel, 4
    bev.limit_method = "NONE"
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return link(smooth(o))


def box_at(name: str, center: Vector, dims, mat, bevel: float = 0.002, segments: int = 4) -> bpy.types.Object:
    bpy.ops.mesh.primitive_cube_add(size=1, location=center)
    o = bpy.context.object
    o.name = name
    o.scale = tuple(dims)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.data.materials.append(mat)
    bev = o.modifiers.new("chanfro", "BEVEL")
    bev.width, bev.segments = bevel, segments
    return link(smooth(o) if segments > 1 else o)


def disc(name: str, center: Vector, r: float, mat) -> bpy.types.Object:
    """Disco virado para a frente (+y), com UV plano para a imagem do olho."""
    bpy.ops.mesh.primitive_circle_add(vertices=64, radius=r, fill_type="NGON", location=center,
                                      rotation=(math.radians(-90), 0, 0))
    o = bpy.context.object
    o.name = name
    o.data.materials.append(mat)
    o.data.uv_layers.new()
    uv = o.data.uv_layers.active.data
    for loop in o.data.loops:
        co = o.data.vertices[loop.vertex_index].co
        # Girado -90° em X: o y local aponta para baixo e o x local fica espelhado
        # para quem olha de frente. Os dois sinais desfazem isso.
        uv[loop.index].uv = (0.5 - co.x / (2 * r), 0.5 - co.y / (2 * r))
    return link(o)


def pivot(objs: list[bpy.types.Object], center: Vector, axis: str, degrees: float) -> None:
    """Gira as peças em volta de `center` (no espaço do mundo)."""
    bpy.context.view_layer.update()  # sem isto, a última peça gira com a escala ainda não aplicada
    m = Matrix.Translation(center) @ Matrix.Rotation(math.radians(degrees), 4, axis) @ Matrix.Translation(-center)
    for o in objs:
        o.matrix_world = m @ o.matrix_world


# ---------------------------------------------------------------- droid


def hull(name: str, points: list[Vector], mat, bevel: float) -> bpy.types.Object:
    """Casco convexo dos pontos: superfícies planas, como uma carenagem facetada."""
    import bmesh

    bm = bmesh.new()
    for p in points:
        bm.verts.new(p)
    bmesh.ops.convex_hull(bm, input=bm.verts)
    loose = [v for v in bm.verts if not v.link_faces]
    bmesh.ops.delete(bm, geom=loose, context="VERTS")
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    coll("Droid").objects.link(o)
    me.materials.append(mat)
    bev = o.modifiers.new("chanfro", "BEVEL")
    bev.width, bev.segments = bevel, 2
    bev.limit_method = "ANGLE"
    return o


def octagon(y: float, zc: float, hw: float, hh: float, chamfer: float) -> list[Vector]:
    """Corte octogonal: retângulo de meia largura hw e meia altura hh com os cantos cortados."""
    cw, ch = hw * chamfer, hh * chamfer
    pts = [(hw - cw, hh), (hw, hh - ch), (hw, -hh + ch), (hw - cw, -hh),
           (-hw + cw, -hh), (-hw, -hh + ch), (-hw, hh - ch), (-hw + cw, hh)]
    return [Vector((x, y, zc + z)) for x, z in pts]


def servo(name: str, at: Vector, axis: Vector, along: Vector, M) -> list[bpy.types.Object]:
    """Caixa do servo de referência com o disco de saída centrado em `at`, virado para `axis`.

    O corpo do servo fica atrás do disco (no sentido -axis) e se estende para `along`."""
    S = P["servo_model"]
    axis, along = axis.normalized(), along.normalized()
    along = (along - axis * along.dot(axis)).normalized()
    side = axis.cross(along)
    t = S["horn_thickness"]
    center = at - axis * (t + S["height"] / 2) + along * (S["length"] / 2 - S["shaft_from_end"])
    bpy.ops.mesh.primitive_cube_add(size=1, location=center)
    body = bpy.context.object
    body.name = name
    body.scale = (S["length"], S["width"], S["height"])
    rot = Matrix((along, side, axis)).transposed().to_quaternion()
    body.rotation_mode = "QUATERNION"
    body.rotation_quaternion = rot
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    body.data.materials.append(M["servo"])
    bev = body.modifiers.new("chanfro", "BEVEL")
    bev.width, bev.segments = 0.0015, 2
    bpy.ops.mesh.primitive_cylinder_add(vertices=40, radius=S["horn_radius"], depth=t)
    horn = bpy.context.object
    horn.name = f"{name} disco"
    orient(horn, at - axis * t, at)
    horn.data.materials.append(M["horn"])
    hb = horn.modifiers.new("chanfro", "BEVEL")
    hb.width, hb.segments = 0.0008, 2
    return [link(body), link(smooth(horn))]


def real_part(sp: dict, M, origin: Vector | None = None) -> bpy.types.Object:
    """Peça real do params["parts"]: caixa ou cilindro, nas medidas de catálogo."""
    c = Vector(sp["center"]) + (origin if origin is not None else Vector())
    pid = sp["id"]
    if pid.startswith(("servo", "ant_")):
        mat = M["servo"]
    elif pid in ("bateria",):
        mat = M["accent"]
    elif pid.startswith(("falante", "mic", "olho", "camera")):
        mat = M["joint"]
    else:
        mat = M.get("_board") or material("Placa", "#2E6B4F", rough=0.6)
        M["_board"] = mat
    if sp["shape"] == "box":
        o = box_at(f"Peca {sp['nome']}", c, sp["size"], mat, 0.0008, 1)
        if sp.get("rot_x_deg"):
            o.rotation_euler = (math.radians(sp["rot_x_deg"]), 0, 0)
    else:
        r, depth = sp["size"]
        rot = {"x": (0, math.radians(90), 0), "y": (math.radians(90), 0, 0), "z": (0, 0, 0)}[sp["axis"]]
        bpy.ops.mesh.primitive_cylinder_add(vertices=40, radius=r, depth=depth, location=c, rotation=rot)
        o = bpy.context.object
        o.name = f"Peca {sp['nome']}"
        o.data.materials.append(mat)
        link(o)
    o["part_id"] = pid
    return o


def build() -> dict[str, list[bpy.types.Object]]:
    c = P["colors"]
    S = P["servo_model"]
    M = {
        "shell": material("Carcaca", c["shell"], rough=0.45),
        "shell_dark": material("Carcaca escura", c["shell_dark"], rough=0.55),
        "metal": material("Metal", c["metal"], rough=0.35, metal=0.8),
        "joint": material("Junta", c["joint"], rough=0.3, metal=0.85),
        "accent": material("Destaque", c["accent"], rough=0.45),
        "bezel": material("Visor", c["bezel"], rough=0.2, metal=0.3),
        "led": emissive("LED", c["accent"], 6.0),
        "eyes": mood_eye_materials(),
        "glass": glass("Lente"),
        "strip": emissive("Luz", P["moods"]["neutra"]["led"], 8.0),
        "grille": material("Grade", "#14161A", rough=0.7),
        "servo": material("Servo", S["color"], rough=0.6),
        "horn": material("Disco do servo", S["horn_color"], rough=0.3, metal=0.9),
    }
    parts: dict[str, list[bpy.types.Object]] = {}

    def add(bone: str, *objs: bpy.types.Object) -> None:
        parts.setdefault(bone, []).extend(objs)

    X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))

    # Pernas: servos à vista em cada junta; a junta visível dobra para trás; pé de pato.
    L = P["leg"]
    for side, sx in (("L", -1), ("R", 1)):
        x = sx * L["hip_x"]
        out = X * sx
        hip, knee, ankle = fz(L["hip"], x), fz(L["knee"], x), fz(L["ankle"], x)
        # Quadril: yaw dentro do corpo, roll com eixo para a frente, pitch com o disco para fora.
        HS = L["hip_stack"]
        add("body", *servo(f"Servo quadril yaw.{side}", hip + Vector((0, *HS["yaw_horn"])), -Z, Y, M))
        # Roll deitado, eixo para a frente, corpo para fora: não invade o meio do tronco.
        add("body", *servo(f"Servo quadril roll.{side}", hip + Vector((0, *HS["roll_horn"])), Y, out, M))
        # Cada servo fica centrado na linha da perna, com o disco para fora; as placas
        # (coxa e canela) ligam o disco de um servo ao corpo do seguinte, como numa perna real.
        S_h = P["servo_model"]["height"]
        horn_at = out * (S_h / 2 + P["servo_model"]["horn_thickness"])
        plate = out * (S_h / 2 + 0.006)
        add(f"thigh.{side}", *servo(f"Servo quadril pitch.{side}", hip + horn_at, out, -Y, M))
        add(f"thigh.{side}",
            block(f"Coxa.{side}", hip + plate, knee + plate, (0.006, L["thigh_size"][1]), M["shell"], 0.0025),
            block(f"Coxa interna.{side}", hip - plate, knee - plate, (0.005, L["thigh_size"][1] * 0.8), M["shell_dark"], 0.002))
        add(f"shin.{side}", *servo(f"Servo joelho.{side}", knee + horn_at, out, hip - knee, M))
        add(f"shin.{side}",
            block(f"Canela.{side}", knee + plate, ankle + plate, (0.005, 0.016), M["metal"], 0.002),
            block(f"Canela interna.{side}", knee - plate, ankle - plate, (0.004, 0.012), M["metal"], 0.0015))
        add(f"foot.{side}", *servo(f"Servo tornozelo.{side}", ankle + horn_at, out, knee - ankle, M))
        f = L["foot"]
        fc = Vector((x, f["forward"], f["height"] / 2))
        # v8.3: com o pé impresso (pecas/pe), ele substitui o pé desenhado (ver o fim do build)
        if not (BODY / "pecas" / "pe" / "pe_dir.stl").exists():
            add(f"foot.{side}", ellipsoid(f"Pe.{side}", fc, (f["width"] / 2, f["length"] / 2, f["height"] / 2), M["shell_dark"]))
        add(f"foot.{side}",
            ellipsoid(f"Ponta do pe.{side}", fc + Vector((0, f["length"] * 0.36, 0.0012)),
                      (f["width"] * 0.36, f["length"] * 0.14, f["height"] * 0.55), M["accent"]))

    # Tronco de droid: casco facetado com fundo plano (bobina e sentar na base), sem rabinho.
    B = P["body"]
    zb = B["bottom"]
    pts = [v for s in B["sections"] for v in octagon(*s, B["chamfer"])]
    torso = hull("Corpo", pts, M["shell"], B["bevel"])
    add("body", torso)
    front = max(s[0] for s in B["sections"])
    back = min(s[0] for s in B["sections"])
    widest = max(B["sections"], key=lambda s: s[2])
    Ch = P["charging"]["coil"]
    # Placa da barriga: plana e escura, onde fica a bobina.
    # O fundo plano do casco é mais estreito que o tronco (os chanfros comem as bordas).
    flat_w = 2 * widest[2] * (1 - B["chamfer"]) - 0.006
    belly = box_at("Placa da barriga", Vector((0, Ch["forward"], zb + 0.0012)), (flat_w, 0.074, 0.0024),
                   M["bezel"], 0.003, 1)
    add("body", belly)
    # Janela do ToF no peito, inclinada para baixo.
    T = P["sensors"]["tof_chest"]
    sec = max(B["sections"], key=lambda s: s[0])
    win_z = zb + sec[3] * 0.55
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0, front + 0.0012, win_z))
    win = bpy.context.object
    win.name = "Janela do ToF"
    win.scale = (T["window"][0], 0.003, T["window"][1])
    win.rotation_euler = (math.radians(T["tilt_down_deg"]), 0, 0)
    win.data.materials.append(M["bezel"])
    add("body", link(win))
    add("body", disc("LED de estado", Vector((0.024, front + 0.0006, win_z + 0.022)), 0.0025, M["led"]))
    # Tampa da bateria na lateral, grelhas de ventilação atrás e embaixo, USB-C de reserva.
    add("body", box_at("Tampa da bateria", Vector((widest[2] - 0.0006, -0.020, zb + 0.030)), (0.004, 0.05, 0.03),
                       M["accent"], 0.002, 1))
    for i in range(4):
        add("body", box_at(f"Ventilacao.{i}", Vector((-0.026 + i * 0.017, back + 0.022, zb + 0.0008)),
                           (0.010, 0.026, 0.002), M["metal"], 0.0006, 1))
    add("body", box_at("USB-C", Vector((0, back + 0.010, zb + 0.022)), (0.010, 0.004, 0.0035), M["joint"], 0.0012, 1))
    for i in range(3):
        add("body", box_at(f"Grelha.{i}", Vector((-0.02, -0.03 + i * 0.009, zb + 2 * widest[3] - 0.0003)),
                           (0.032, 0.0045, 0.003), M["metal"], 0.0008, 1))

    # Volumes internos (aparecem na vista por dentro).
    inner = [real_part(sp, M) for sp in P["parts"]["list"] if sp["frame"] == "body"]
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=Ch["radius"], depth=Ch["thickness"],
                                        location=(0, Ch["forward"], zb + Ch["wall"] + Ch["thickness"] / 2))
    coil = bpy.context.object
    coil.name = "Bobina"
    coil.data.materials.append(material("Cobre", "#B87333", rough=0.35, metal=0.9))
    inner.append(link(coil))
    bpy.ops.mesh.primitive_torus_add(major_radius=Ch["magnet_ring_radius"], minor_radius=0.0015,
                                     location=(0, Ch["forward"], zb + Ch["wall"] + 0.0015))
    ring = bpy.context.object
    ring.name = "Anel de imas"
    ring.data.materials.append(M["metal"])
    inner.append(link(smooth(ring)))
    for o in inner:
        o.hide_render = True
    P["_inner"] = inner
    P["_shell"] = [torso, belly]
    add("body", *inner)

    # Base de carregamento, ao lado: placa com bobina, ímãs e o marcador para a câmera.
    D = P["charging"]["dock"]
    dx, dy = D["at"]
    dw, dl, dh = D["size"]
    base_objs = [box_at("Base", Vector((dx, dy, dh / 2)), (dw, dl, dh), M["shell_dark"], 0.006, 3)]
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=Ch["radius"] + 0.006, depth=0.0016,
                                        location=(dx, dy + 0.01, dh + 0.0008))
    pad = bpy.context.object
    pad.name = "Area de carga"
    pad.data.materials.append(M["accent"])
    base_objs.append(link(pad))
    sign = box_at("Placa do marcador", Vector((dx, dy - dl / 2 + 0.004, dh + D["marker"] / 2 + 0.006)),
                  (D["marker"] + 0.01, 0.006, D["marker"] + 0.01), M["shell"], 0.002, 1)
    base_objs.append(sign)
    mk = D["marker"]
    cells = [[1, 1, 1, 1, 1, 1], [1, 0, 1, 0, 0, 1], [1, 1, 0, 0, 1, 1], [1, 0, 0, 1, 0, 1], [1, 0, 1, 1, 0, 1],
             [1, 1, 1, 1, 1, 1]]  # um marcador de exemplo, só para o render
    black = material("Marcador", "#111111", rough=0.8)
    cs = mk / 6
    for r_, row in enumerate(cells):
        for c_, v in enumerate(row):
            if v:
                base_objs.append(box_at(f"Celula.{r_}.{c_}", Vector((dx - mk / 2 + cs * (c_ + 0.5), dy - dl / 2 + 0.008,
                                        dh + 0.006 + mk - cs * (r_ + 0.5) + 0.0)), (cs, 0.0012, cs), black, 0.0001, 1))
    for o in base_objs:
        link(o, "Estudio")

    # Pescoço: dois segmentos octogonais, com os servos à vista nas pontas.
    N = P["neck"]
    nb, nm, nt = fz(N["base"]), fz(N["mid"]), fz(N["top"])

    def prism(name, a, b, r):
        bpy.ops.mesh.primitive_cylinder_add(vertices=N["sides"], radius=r, depth=(b - a).length)
        o = bpy.context.object
        o.name = name
        orient(o, a, b)
        o.data.materials.append(M["shell"])
        bev = o.modifiers.new("chanfro", "BEVEL")
        bev.width, bev.segments = 0.0015, 1
        return link(o)

    # Servo da base do pescoço: o corpo fica preso no tronco (na torre da estrutura) e só o
    # disco gira com o pescoço.
    sp_body, sp_disc = servo("Servo pescoco", nb + X * (N["radius"] + 0.004), X, -Y, M)
    add("body", sp_body)
    add("neck", prism("Pescoco baixo", nb, nm, N["radius"]), sp_disc)
    add("neck2", prism("Pescoco alto", nm, nt, N["radius"] * 0.9))
    # O servo de acenar fica preso ao topo do pescoço (o disco move a cabeça).
    hp_body, hp_disc = servo("Servo cabeca pitch", nt + X * (N["radius"] + 0.004), X, Y * N.get("head_pitch_along", 1), M)
    add("neck2", hp_body)
    add("acenar", hp_disc)  # o disco gira com o estágio de acenar

    # Cabeça expressiva: visor com dois olhos de 1,28" sob lentes, faixa de luz, câmera,
    # grades de som e antenas-orelhas articuladas.
    H = P["head"]
    hc = fz(H["center"])
    w, ln, h = H["size"]
    head = [box_at("Cabeca", hc, (w, ln, h), M["shell"], H["bevel"], H.get("bevel_segments", 4))]
    vw, vd, vh = H["visor"]["size"]
    vc = hc + Vector((0, ln / 2 - vd * 0.3, -0.004))
    front = vd / 2
    head.append(box_at("Visor", vc, (vw, vd, vh), M["bezel"], 0.008, 1))
    E = H["eye"]
    P["_eye_objs"] = {}
    for sx in (-1, 1):
        sd = "L" if sx < 0 else "R"
        ec = vc + Vector((sx * E["x"], front + 0.0004, 0.0))
        eye = disc(f"Olho.{sd}", ec, E["radius"], M["eyes"]["neutra"][sd])
        P["_eye_objs"][sd] = eye
        head.append(eye)
        bpy.ops.mesh.primitive_torus_add(major_radius=E["radius"] + E["bezel"] / 2, minor_radius=E["bezel"] / 2,
                                         location=ec, rotation=(math.radians(90), 0, 0))
        rim = bpy.context.object
        rim.name = f"Aro do olho.{sd}"
        rim.data.materials.append(M["metal"])
        head.append(link(smooth(rim)))
        lens = ellipsoid(f"Lente.{sd}", ec + Vector((0, 0.0004, 0)), (E["radius"], E["lens_bulge"], E["radius"]), M["glass"])
        head.append(lens)
    LS = H["led_strip"]
    # A faixa fica no chanfro de baixo da frente da cabeça, logo abaixo do visor, deitada a 45°
    # como o chanfro e meio afundada nele (antes ficava solta no ar, à frente do chanfro).
    bev = H["bevel"]
    cz = -h / 2 + bev * 0.25                      # um quarto do chanfro a partir de baixo
    cy = ln / 2 - bev + (cz + h / 2)              # ponto do chanfro nessa altura
    nrm = Vector((0, 1, -1)).normalized()
    strip = box_at("Faixa de luz", hc + Vector((0, cy, cz)) + nrm * (LS["size"][1] / 2 - 0.001),
                   LS["size"], M["strip"], 0.0008, 1)
    strip.rotation_euler = (math.radians(-45), 0, 0)
    head.append(strip)
    C = H["camera"]
    cam_at = vc + Vector((0, front + 0.0004, C["above_eyes"]))
    head.append(disc("Camera", cam_at, C["radius"], M["joint"]))
    bpy.ops.mesh.primitive_torus_add(major_radius=C["radius"] + 0.001, minor_radius=0.0007,
                                     location=cam_at, rotation=(math.radians(90), 0, 0))
    cring = bpy.context.object
    cring.name = "Aro da camera"
    cring.data.materials.append(M["horn"])
    head.append(link(smooth(cring)))
    SP = H["speaker"]
    for sx in (-1, 1):
        sc = hc + Vector((sx * (w / 2 + 0.0004), -0.012, -0.004))
        bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=SP["radius"], depth=0.002, location=sc,
                                            rotation=(0, math.radians(90), 0))
        g = bpy.context.object
        g.name = f"Grade de som.{sx}"
        g.data.materials.append(M["grille"])
        head.append(link(smooth(g)))
        for k in range(1, SP["rings"] + 1):
            bpy.ops.mesh.primitive_torus_add(major_radius=SP["radius"] * k / (SP["rings"] + 0.5), minor_radius=0.0006,
                                             location=sc + Vector((sx * 0.0012, 0, 0)), rotation=(0, math.radians(90), 0))
            ring = bpy.context.object
            ring.name = f"Anel da grade.{sx}.{k}"
            ring.data.materials.append(M["metal"])
            head.append(link(smooth(ring)))
    head.append(box_at("Faixa", hc + Vector((0, -0.004, h / 2 - 0.0005)), (0.012, ln * 0.55, 0.003), M["accent"], 0.001, 1))
    head_inner = [real_part(sp, M, hc) for sp in P["parts"]["list"] if sp["frame"] == "head"]
    for o in head_inner:
        o.hide_render = True
    P["_inner"] += head_inner
    P["_shell"].append(head[0])
    head += head_inner
    tilt = Matrix.Translation(hc) @ Matrix.Rotation(math.radians(H["tilt_deg"]), 4, "X") @ Matrix.Translation(-hc)
    pivot(head, hc, "X", H["tilt_deg"])
    add("head", *head)
    # Entre o pescoço e a cabeça: o microservo de inclinar (roll) fica à vista, preso no estágio
    # de acenar, com o disco para a frente; o disco gira com o estágio de inclinar.
    free = [real_part(sp, M) for sp in P["parts"]["list"] if sp["frame"] == "free"]
    P["_inner"] += free
    add("acenar", *free)
    for sp in P["parts"]["list"]:
        if sp["id"] == "servo_roll":
            rc, rs = Vector(sp["center"]), Vector(sp["size"])
            bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.007, depth=0.002,
                                                location=(0, rc.y + rs.y / 2 + 0.001, rc.z), rotation=(math.radians(90), 0, 0))
            rd = bpy.context.object
            rd.name = "Servo cabeca roll disco"
            rd.data.materials.append(M["horn"])
            add("roll_cabeca", link(smooth(rd)))
            P["_roll_axis"] = Vector((0, rc.y, rc.z))

    # Antenas-orelhas: cada uma tem seu osso; o microservo fica dentro da cabeça.
    A = P["antenna"]
    P["_antenna"] = {}
    for sx in (-1, 1):
        sd = "L" if sx < 0 else "R"
        hub = tilt @ fz(A["hub"], sx * A["x"])
        up = (tilt.to_3x3() @ Vector((0, 0, 1))).normalized()
        tip = hub + up * A["length"]
        bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.0055, depth=0.006, location=hub,
                                            rotation=(0, math.radians(90), 0))
        hb = bpy.context.object
        hb.name = f"Base da antena.{sd}"
        hb.data.materials.append(M["horn"])
        parts_a = [link(smooth(hb)),
                   rod(f"Antena.{sd}", hub, tip, A["radius"], M["metal"]),
                   ball(f"Ponta da antena.{sd}", tip, A["tip_radius"], M["led"] if sx > 0 else M["accent"])]
        add(f"antenna.{sd}", *parts_a)
        P["_antenna"][sd] = (hub, tip)

    # Braços (opcionais; desligados na versão preferida).
    R = P["arm"]
    arms = []
    for side, sx in (("L", -1), ("R", 1)):
        sh = Vector((sx * R["shoulder"][0], R["shoulder"][1], R["shoulder"][2]))
        el = sh + Vector((sx * 0.15, 0.5, -0.85)).normalized() * R["upper_len"]
        hand = el + Vector((0, 0.85, -0.35)).normalized() * R["fore_len"]
        up = [block(f"Braco.{side}", sh, el, R["upper_size"], M["shell"], 0.005),
              ball(f"Ombro.{side}", sh, 0.013, M["joint"])]
        fo = [rod(f"Antebraco.{side}", el, hand, R["fore_radius"], M["metal"]),
              ball(f"Mao.{side}", hand, R["hand_radius"], M["accent"])]
        add(f"upperarm.{side}", *up)
        add(f"forearm.{side}", *fo)
        arms += up + fo
        P.setdefault("_arm_pts", {})[side] = (sh, el, hand)
    P["_arm_objs"] = arms

    # Peças estruturais impressas (blender/pecas.py gera os STL; rode-o antes): o que prende
    # pernas e pescoço ao tronco. Ficam na pose de referência, no osso que as carrega.
    printed = material("Peca impressa", c["shell_dark"], rough=0.6)
    for bone, fname, name in (
        ("body", "tronco/chassi.stl", "Chassi"),
        ("body", "quadril/quadril_A_dir.stl", "Suporte quadril A.R"),
        ("body", "quadril/quadril_A_esq.stl", "Suporte quadril A.L"),
        ("body", "quadril/quadril_B_dir.stl", "Suporte quadril B.R"),
        ("body", "quadril/quadril_B_esq.stl", "Suporte quadril B.L"),
        ("neck", "pescoco/pescoco.stl", "Suporte pescoco"),
        ("acenar", "pescoco/suporte_roll.stl", "Suporte roll"),
        ("roll_cabeca", "pescoco/prato_yaw.stl", "Prato yaw"),
        ("foot.R", "pe/pe_dir.stl", "Pe.R"),
        ("foot.L", "pe/pe_esq.stl", "Pe.L"),
    ):
        path = BODY / "pecas" / fname
        if not path.exists():
            print(f"aviso: {fname} não existe; rode blender/pecas.py", file=sys.stderr)
            continue
        bpy.ops.wm.stl_import(filepath=str(path), global_scale=0.001)
        o = bpy.context.object
        o.name = name
        o.data.materials.clear()
        o.data.materials.append(printed)
        add(bone, link(o))
    return parts


def set_arms(visible: bool) -> None:
    for o in P["_arm_objs"]:
        o.hide_render = not visible
        o.hide_viewport = not visible


def rig(parts: dict[str, list[bpy.types.Object]]) -> bpy.types.Object:
    """Um osso por segmento; o nome diz quais servos movem aquele osso."""
    arm_data = bpy.data.armatures.new("Droid_rig")
    rig_obj = bpy.data.objects.new("Droid_rig", arm_data)
    coll("Droid").objects.link(rig_obj)
    bpy.context.view_layer.objects.active = rig_obj
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones

    def bone(name: str, head: Vector, tail: Vector, parent: str | None = None):
        b = eb.new(name)
        b.head, b.tail = head, tail
        if parent:
            b.parent = eb[parent]
        return b

    L = P["leg"]
    bc = fz(P["body"]["center"])
    bone("body", bc - Vector((0, 0, 0.04)), bc + Vector((0, 0, 0.03)))
    for side, sx in (("L", -1), ("R", 1)):
        x = sx * L["hip_x"]
        hip, knee, ankle = fz(L["hip"], x), fz(L["knee"], x), fz(L["ankle"], x)
        bone(f"thigh.{side}", hip, knee, "body")
        bone(f"shin.{side}", knee, ankle, f"thigh.{side}")
        bone(f"foot.{side}", ankle, Vector((x, L["foot"]["forward"] + L["foot"]["length"] / 2, 0.006)), f"shin.{side}")
        sh, el, hand = P["_arm_pts"][side]
        bone(f"upperarm.{side}", sh, el, "body")
        bone(f"forearm.{side}", el, hand, f"upperarm.{side}")
    N, H = P["neck"], P["head"]
    bone("neck", fz(N["base"]), fz(N["mid"]), "body")
    bone("neck2", fz(N["mid"]), fz(N["top"]), "neck")
    # Três estágios entre o pescoço e a cabeça, como os servos: acenar (no topo do pescoço),
    # inclinar (microservo deitado) e girar (servo dentro da cabeça, osso "head").
    nt_ = fz(N["top"])
    bone("acenar", nt_, nt_ + Vector((0, 0.015, 0)), "neck2")
    ra = P.get("_roll_axis", nt_ + Vector((0, 0.03, 0.007)))
    bone("roll_cabeca", ra, ra + Vector((0, 0.015, 0)), "acenar")
    bone("head", nt_, fz(H["center"]) + Vector((0, 0.03, 0.02)), "roll_cabeca")
    for sd, (hub, tip) in P["_antenna"].items():
        bone(f"antenna.{sd}", hub, tip, "head")
    bpy.ops.object.mode_set(mode="OBJECT")

    for bname, objs in parts.items():
        for o in objs:
            mw = o.matrix_world.copy()
            o.parent = rig_obj
            o.parent_type = "BONE"
            o.parent_bone = bname
            o.matrix_world = mw

    # Limites aproximados dos servos, para a pose não atravessar o corpo.
    limits = {
        "thigh": (-60, 60), "shin": (-5, 120), "foot": (-45, 45),
        "upperarm": (-60, 170), "forearm": (-130, 5), "neck": (-35, 35), "neck2": (-40, 40), "acenar": (-40, 40), "roll_cabeca": (-25, 25), "head": (-60, 60), "antenna": (-90, 90),
    }
    for pb in rig_obj.pose.bones:
        lo, hi = limits.get(pb.name.split(".")[0], (-180, 180))
        c = pb.constraints.new("LIMIT_ROTATION")
        c.use_limit_x = True
        c.min_x, c.max_x = math.radians(lo), math.radians(hi)
        c.owner_space = "LOCAL"
    rig_obj.show_in_front = True
    return rig_obj


# ---------------------------------------------------------------- estúdio


def studio() -> None:
    scene = bpy.context.scene
    for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            scene.render.engine = eng
            break
        except TypeError:
            continue
    scene.render.resolution_x = scene.render.resolution_y = 1200
    scene.unit_settings.system = "METRIC"
    try:
        scene.view_settings.view_transform = "AgX"
    except TypeError:
        pass

    world = bpy.data.worlds.new("Estudio")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = hex_rgba("#DDE1E5")
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.6
    scene.world = world

    bpy.ops.mesh.primitive_plane_add(size=6, location=(0, 0, 0))
    floor = link(bpy.context.object, "Estudio")
    floor.name = "Chao"
    floor.data.materials.append(material("Chao", "#C9CED3", rough=0.9))

    def light(name: str, kind: str, loc, energy: float, rot=(0, 0, 0), size: float = 1.0) -> None:
        data = bpy.data.lights.new(name, kind)
        data.energy = energy
        if kind == "AREA":
            data.size = size
        o = bpy.data.objects.new(name, data)
        o.location = loc
        o.rotation_euler = rot
        coll("Estudio").objects.link(o)

    light("Sol", "SUN", (1, 1, 3), 3.0, rot=(math.radians(40), 0, math.radians(35)))
    light("Recorte", "AREA", (-0.8, -0.9, 0.9), 60, rot=(math.radians(60), 0, math.radians(-140)), size=0.8)
    light("Preenchimento", "AREA", (0.9, 1.1, 0.5), 40, rot=(math.radians(70), 0, math.radians(140)), size=1.2)


def camera(name: str, loc, target=(0, 0.02, 0.235)) -> bpy.types.Object:
    cam = bpy.data.objects.new(name, bpy.data.cameras.new(name))
    cam.data.lens = 60
    cam.location = loc
    d = Vector(target) - Vector(loc)
    cam.rotation_mode = "QUATERNION"
    cam.rotation_quaternion = d.to_track_quat("-Z", "Y")
    coll("Estudio").objects.link(cam)
    return cam


def shot(name: str, loc) -> None:
    scene = bpy.context.scene
    scene.camera = camera(f"Camera {name}", loc)
    scene.render.filepath = str(BODY / "renders" / f"{name}.png")
    bpy.ops.render.render(write_still=True)


def _probe(rig_obj, name: str, euler, want) -> float:
    """Sinal (+1/-1) para que girar `name` por `euler` mova a ponta do osso na direção `want`."""
    pb = rig_obj.pose.bones[name]
    pb.rotation_mode = "XYZ"
    bpy.context.view_layer.update()
    before = rig_obj.matrix_world @ pb.tail
    pb.rotation_euler = euler
    bpy.context.view_layer.update()
    after = rig_obj.matrix_world @ pb.tail
    pb.rotation_euler = (0, 0, 0)
    bpy.context.view_layer.update()
    return 1.0 if (after - before).dot(Vector(want)) > 0 else -1.0


def apply_mood(rig_obj, mood: str, signs: dict) -> None:
    """Olhos, luz, antenas e pose do pescoço/cabeça de um humor do params."""
    spec = P["moods"][mood]
    M_eyes = bpy.data.materials
    for sd, obj in P["_eye_objs"].items():
        obj.data.materials[0] = M_eyes[f"Olho {mood} {sd}"]
    strip = bpy.data.materials["Luz"].node_tree.nodes["Principled BSDF"]
    strip.inputs["Emission Color"].default_value = hex_rgba(spec["led"])
    strip.inputs["Base Color"].default_value = hex_rgba(spec["led"])
    pb = rig_obj.pose.bones
    for b in pb:
        b.rotation_mode = "XYZ"
        b.rotation_euler = (0, 0, 0)
    r = math.radians
    pb["neck"].rotation_euler = (signs["neck"] * r(spec["neck"]), 0, 0)
    pb["head"].rotation_euler = (signs["head_pitch"] * r(spec["head"][0]), r(spec["head"][1]), 0)
    back, out = spec["antenna"]
    for sd in ("L", "R"):
        pb[f"antenna.{sd}"].rotation_euler = (signs["ant_back"] * r(back), 0, signs[f"ant_out.{sd}"] * r(out))
    bpy.context.view_layer.update()


def head_shot(name: str) -> None:
    H = P["head"]
    hc = fz(H["center"])
    scene = bpy.context.scene
    cam = camera(f"Camera {name}", (hc.x + 0.32, hc.y + 0.42, hc.z + 0.10), target=(hc.x, hc.y, hc.z - 0.01))
    cam.data.lens = 70
    scene.camera = cam
    scene.render.filepath = str(BODY / "renders" / f"{name}.png")
    bpy.ops.render.render(write_still=True)


def render(rig_obj: bpy.types.Object) -> None:
    out = BODY / "renders"
    out.mkdir(exist_ok=True)
    set_arms(bool(P["arm"]["enabled"]))
    signs = P["_signs"]
    apply_mood(rig_obj, "neutra", signs)
    shot("frente", (0, 1.15, 0.26))
    shot("lado", (1.15, 0, 0.26))
    shot("tres_quartos", (0.78, 0.82, 0.42))
    for o in P["_shell"]:
        o.hide_render = True
    for o in P["_inner"]:
        o.hide_render = False
    shot("por_dentro", (0.55, 0.62, 0.42))
    for o in P["_shell"]:
        o.hide_render = False
    for o in P["_inner"]:
        o.hide_render = True
    D = P["charging"]["dock"]
    scene = bpy.context.scene
    scene.camera = camera("Camera base", (D["at"][0] + 0.45, 0.55, 0.40), target=(D["at"][0] * 0.55, 0.0, 0.12))
    scene.render.filepath = str(BODY / "renders" / "com_base.png")
    bpy.ops.render.render(write_still=True)
    for mood in P["moods"]:
        if mood.startswith("_") or mood == "piscando":
            continue
        apply_mood(rig_obj, mood, signs)
        head_shot(f"cabeca_{mood}")
    apply_mood(rig_obj, "neutra", signs)


def mood_signs(rig_obj) -> dict:
    """Descobre o sentido de giro de cada osso, para os ângulos do params terem um significado só."""
    for b in rig_obj.pose.bones:
        b.rotation_mode = "XYZ"
        b.rotation_euler = (0, 0, 0)
    return {
        "neck": _probe(rig_obj, "neck", (math.radians(10), 0, 0), (0, 1, -1)),         # + inclina para a frente
        "head_pitch": _probe(rig_obj, "head", (math.radians(10), 0, 0), (0, 0, -1)),   # + abaixa a cabeça
        "ant_back": _probe(rig_obj, "antenna.R", (math.radians(20), 0, 0), (0, -1, 0)),  # + para trás
        "ant_out.L": _probe(rig_obj, "antenna.L", (0, 0, math.radians(20)), (-1, 0, 0)),  # + para fora
        "ant_out.R": _probe(rig_obj, "antenna.R", (0, 0, math.radians(20)), (1, 0, 0)),
    }


def render_palettes() -> None:
    """Uma vista 3/4 do droid em cada paleta de params.json → palettes (renders/cores_<nome>.png)."""
    base = dict(P["colors"])
    out = BODY / "renders"
    out.mkdir(exist_ok=True)
    for name, pal in P["palettes"].items():
        if name.startswith("_"):
            continue
        P["colors"] = {**base, **pal}
        for key in ("_arm_pts", "_arm_objs", "_eye_objs", "_antenna", "_inner", "_shell"):
            P.pop(key, None)
        reset()
        studio()
        parts = build()
        rig_obj = rig(parts)
        set_arms(bool(P["arm"]["enabled"]))
        apply_mood(rig_obj, "neutra", mood_signs(rig_obj))
        for o in bpy.data.collections["Estudio"].objects:
            if o.name.startswith(("Base", "Area de carga", "Placa do marcador", "Celula")):
                o.hide_render = True
        shot(f"cores_{name}", (0.78, 0.82, 0.42))
    P["colors"] = base


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if "--cores" in argv:
        render_palettes()
        return
    nome = ""
    if "--paleta" in argv:
        nome = argv[argv.index("--paleta") + 1]
        P["colors"] = {**P["colors"], **P["palettes"][nome]}
    reset()
    studio()
    parts = build()
    rig_obj = rig(parts)
    set_arms(bool(P["arm"]["enabled"]))
    P["_signs"] = mood_signs(rig_obj)
    apply_mood(rig_obj, "neutra", P["_signs"])  # o .blend abre já com as antenas na pose neutra
    blend = HERE / (f"droid_base_{nome}.blend" if nome else "droid_base.blend")
    bpy.ops.wm.save_as_mainfile(filepath=str(blend))
    print(f"salvo: {blend}")
    if "--render" in argv:
        render(rig_obj)
        bpy.ops.wm.save_as_mainfile(filepath=str(blend))
        print(f"renders em: {BODY / 'renders'}")


main()
