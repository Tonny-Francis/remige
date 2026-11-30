"""Gera as peças para imprimir (STL, em mm) a partir do params.json.

    blender -b -P blender/pecas.py                 cabeça, pescoço, antenas, base de bancada
    blender -b -P blender/pecas.py -- --render     também uma vista das peças montadas

Saída em pecas/<grupo>/*.stl e pecas/relatorio.json (malha fechada, medidas e folgas).
Primeiro protótipo: cabeça e pescoço numa base de bancada, sem o tronco.

Medidas de catálogo a conferir com as peças na mão (a folga de encaixe é FIT):
- disco do STS3215: 4 furos de Ø2,2 em raio 8 mm e furo central de Ø5;
- disco do SCS0009: furo central de Ø3 e 2 furos de Ø1,6 em raio 4,5 mm;
- eixo traseiro (idler) do STS3215: pino de Ø3.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
P = json.loads((ROOT / "params.json").read_text())
OUT = ROOT / "pecas"
WALL = 0.0012  # casca da cabeça: v8.3 (30/11/2026) de 2 para 1,4 e depois 1,2 mm, para tirar peso; nervuras a desenhar
FIT = 0.0003  # folga de encaixe por lado
HORN_STS = {"r": 0.0125, "holes_r": 0.008, "hole": 0.0011, "center": 0.0025}
HORN_SCS = {"r": 0.007, "holes_r": 0.0045, "hole": 0.0008, "center": 0.0015}
S = P["servo_model"]


# ---------------------------------------------------------------- malhas


def new_obj(name: str, bm: bmesh.types.BMesh) -> bpy.types.Object:
    bmesh.ops.triangulate(bm, faces=bm.faces)  # cantos do chanfro viram n-gonos tortos; o booleano exato não gosta
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def box(name, center, dims, chamfer: float = 0.0, rot: Matrix | None = None):
    """Caixa com as arestas chanfradas: casco convexo de três caixas (sólido limpo para os booleanos)."""
    w, l, h = (d / 2 for d in dims)
    c = min(chamfer, w, l, h) if chamfer > 0 else 0.0
    pts = []
    for hw, hl, hh in ((w, l - c, h - c), (w - c, l, h - c), (w - c, l - c, h)):
        pts += [Vector((sx * hw, sy * hl, sz * hh)) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
    bm = bmesh.new()
    for p in pts:
        bm.verts.new(p)
    bmesh.ops.convex_hull(bm, input=bm.verts)
    loose = [v for v in bm.verts if not v.link_faces]
    bmesh.ops.delete(bm, geom=loose, context="VERTS")
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-9)
    if rot is not None:
        bmesh.ops.transform(bm, matrix=rot, verts=bm.verts)
    bmesh.ops.translate(bm, vec=Vector(center), verts=bm.verts)
    return new_obj(name, bm)


def cyl(name, center, r, depth, axis="z", verts=48, rot: Matrix | None = None):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=verts, radius1=r, radius2=r, depth=depth)
    m = {"x": Matrix.Rotation(math.radians(90), 4, "Y"), "y": Matrix.Rotation(math.radians(90), 4, "X"),
         "z": Matrix()}[axis]
    if rot is not None:
        m = rot @ m
    bmesh.ops.transform(bm, matrix=m, verts=bm.verts)
    bmesh.ops.translate(bm, vec=Vector(center), verts=bm.verts)
    return new_obj(name, bm)


def hull(name, pts):
    bm = bmesh.new()
    for p in pts:
        bm.verts.new(p)
    bmesh.ops.convex_hull(bm, input=bm.verts)
    loose = [v for v in bm.verts if not v.link_faces]
    bmesh.ops.delete(bm, geom=loose, context="VERTS")
    return new_obj(name, bm)


def circle_pts(center: Vector, r: float, axis: str, n=32):
    out = []
    for i in range(n):
        a = 2 * math.pi * i / n
        c, s = r * math.cos(a), r * math.sin(a)
        d = {"x": Vector((0, c, s)), "y": Vector((c, 0, s)), "z": Vector((c, s, 0))}[axis]
        out.append(center + d)
    return out


def plate_hull(name, center: Vector, r: float, axis: str, thick: float, rect_pts):
    """Placa: casco convexo de um disco (no disco do servo) e de um retângulo, com espessura."""
    off = {"x": Vector((thick, 0, 0)), "y": Vector((0, thick, 0)), "z": Vector((0, 0, thick))}[axis]
    pts = []
    for p in circle_pts(center, r, axis) + [Vector(q) for q in rect_pts]:
        pts += [p, p + off]
    return hull(name, pts)


def volume(o) -> float:
    bm = bmesh.new()
    bm.from_mesh(o.data)
    v = abs(bm.calc_volume())
    bm.free()
    return v


def boolean(target, cutter, op="DIFFERENCE"):
    """Booleano com conferência de volume.

    O solver exato às vezes devolve vazio ou ignora o corte quando há faces coincidentes;
    aí tenta de novo com um empurrão de 1 µm e, por fim, com o solver FLOAT."""
    v0, vc = volume(target), volume(cutter)
    backup = target.data.copy()
    tries = [("MANIFOLD", Vector()), ("EXACT", Vector()), ("EXACT", Vector((1.3e-6, 0.7e-6, 1.1e-6)))]
    for solver, jitter in tries:
        cutter.location = jitter
        m = target.modifiers.new("b", "BOOLEAN")
        m.operation, m.solver, m.object = op, solver, cutter
        bpy.context.view_layer.objects.active = target
        bpy.ops.object.modifier_apply(modifier=m.name)
        v = volume(target)
        if op == "UNION":
            ok = max(v0, vc) - 1e-9 <= v <= v0 + vc + 1e-9 and len(target.data.vertices) > 0
        else:
            ok = 0 < v <= v0 + 1e-9
        if ok:
            break
        target.data = backup.copy()
    else:
        print(f"AVISO: booleano {op} falhou em {target.name}")
    bpy.data.meshes.remove(backup)
    bpy.data.objects.remove(cutter, do_unlink=True)
    bm = bmesh.new()
    bm.from_mesh(target.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-7)
    bm.to_mesh(target.data)
    bm.free()
    return target


def union(target, *others):
    for o in others:
        boolean(target, o, "UNION")
    return target


def cut(target, *others):
    for o in others:
        boolean(target, o, "DIFFERENCE")
    return target


def join_cutters(name, objs):
    """Junta vários furos num objeto só (um booleano em vez de dezenas)."""
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    objs[0].name = name
    return objs[0]


def horn_holes(center: Vector, axis: str, depth: float, horn=HORN_STS):
    """Furos para parafusar no disco do servo (centro + 4, ou centro + 2 no micro)."""
    holes = [cyl("furo", center, horn["center"], depth, axis, 24)]
    n = 4 if horn is HORN_STS else 2
    for i in range(n):
        a = 2 * math.pi * i / n + math.pi / 4
        c, s = horn["holes_r"] * math.cos(a), horn["holes_r"] * math.sin(a)
        d = {"x": Vector((0, c, s)), "y": Vector((c, 0, s)), "z": Vector((c, s, 0))}[axis]
        holes.append(cyl("furo", center + d, horn["hole"], depth, axis, 16))
    return join_cutters("furos do disco", holes)


def check(o) -> dict:
    bm = bmesh.new()
    bm.from_mesh(o.data)
    nm = sum(1 for e in bm.edges if not e.is_manifold)
    vol = bm.calc_volume()
    bm.free()
    dims = [round(d * 1000, 1) for d in o.dimensions]
    return {"malha_fechada": nm == 0, "arestas_abertas": nm, "volume_cm3": round(abs(vol) * 1e6, 1), "medidas_mm": dims}


def export(o, group: str, name: str, report: dict, note: str = "") -> None:
    path = OUT / group / f"{name}.stl"
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    o.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.ops.wm.stl_export(filepath=str(path), export_selected_objects=True, global_scale=1000.0,
                          apply_modifiers=True, ascii_format=False)
    info = check(o)
    info["arquivo"] = f"pecas/{group}/{name}.stl"
    if note:
        info["nota"] = note
    report[name] = info


# ---------------------------------------------------------------- cabeça


def head_pieces(report: dict) -> list:
    H = P["head"]
    w, ln, h = H["size"]
    bev = H["bevel"]
    vw, vd, vh = H["visor"]["size"]
    vc = Vector((0, ln / 2 - vd * 0.3, -0.004))
    E = H["eye"]
    parts = {sp["id"]: sp for sp in P["parts"]["list"]}

    shell = box("casca", (0, 0, 0), (w, ln, h), bev)
    union(shell, box("visor", vc, (vw, vd, vh), 0.008))
    inner = box("vazio", (0, 0, 0), (w - 2 * WALL, ln - 2 * WALL, h - 2 * WALL), bev - WALL * (math.sqrt(2) - 1))
    cut(shell, inner)

    front = vc.y + vd / 2
    cutters = []
    for sx in (-1, 1):
        ec = Vector((sx * E["x"], 0, vc.z))
        eye = parts["olho_R" if sx > 0 else "olho_L"]
        r_mod = eye["size"][0] + FIT
        # bolso da placa redonda por dentro, com 1 mm de pele na frente; janela da tela atravessa
        cutters.append(cyl("bolso olho", ec + Vector((0, front - 0.001 - 0.004, 0)), r_mod, 0.008, "y", 64))
        cutters.append(cyl("janela olho", ec + Vector((0, front, 0)), E["radius"], 0.006, "y", 64))
    cam = parts["camera"]
    cutters.append(cyl("camera", Vector((0, front - 0.01, cam["center"][2])), cam["size"][0] + FIT, 0.03, "y", 32))
    # grades de som nas laterais (furos de Ø1,6 em colmeia dentro de r 12 mm)
    SPK = H["speaker"]
    for sx in (-1, 1):
        holes = []
        c0 = Vector((sx * w / 2, -0.012, -0.004))
        step = 0.0028
        for i in range(-5, 6):
            for j in range(-5, 6):
                y = i * step + (step / 2 if j % 2 else 0)
                z = j * step * 0.866
                if y * y + z * z <= (SPK["radius"] - 0.002) ** 2:
                    holes.append(cyl("furo som", c0 + Vector((0, y, z)), 0.0008, 0.008, "x", 12))
        cutters.append(join_cutters("grade", holes))
    for sx in (-1, 1):
        mic = parts["mic_R" if sx > 0 else "mic_L"]["center"]
        cutters.append(cyl("mic", Vector((mic[0], mic[1], h / 2)), 0.0007, 0.008, "z", 12))
        A = P["antenna"]
        hub_y = A["hub"][0] - H["center"][0]
        cutters.append(cyl("antena", Vector((sx * A["x"], hub_y, h / 2)), 0.0035, 0.008, "z", 24))
    # embaixo: passagem do disco do servo de yaw e dos cabos
    yaw = parts["servo_yaw"]
    shaft_y = yaw["center"][1] + yaw["size"][1] / 2 - S["shaft_from_end"]
    cutters.append(cyl("disco yaw", Vector((0, shaft_y, -h / 2)), S["horn_radius"] + 0.0015, 0.008, "z", 48))
    cutters.append(cyl("cabos", Vector((0, -0.03, -h / 2)), 0.0045, 0.008, "z", 24))
    for c in cutters:
        cut(shell, c)

    # berço do servo de yaw, colado no fundo por dentro
    sy, sz = yaw["center"][1], yaw["center"][2]
    sl = box("berco", (0, sy, -h / 2 + WALL + 0.010), (S["width"] + 2 * (FIT + 0.0018), S["length"] + 2 * (FIT + 0.0018), 0.020))
    cut(sl, box("berco vazio", (0, sy, -h / 2 + WALL + 0.010), (S["width"] + 2 * FIT, S["length"] + 2 * FIT, 0.03)))
    union(shell, sl)

    # divide em frente e traseira, com um rebaixo para encaixar
    split = 0.02
    rear = shell.copy()
    rear.data = shell.data.copy()
    bpy.context.scene.collection.objects.link(rear)
    rear.name = "cabeca_traseira"
    big = 0.3
    cut(shell, box("corta tras", (0, split - big / 2, 0), (big, big, big)))
    shell.name = "cabeca_frente"
    cut(rear, box("corta frente", (0, split + big / 2, 0), (big, big, big)))
    lip = box("rebaixo", (0, split - 0.002, 0), (w - 2 * WALL - 2 * FIT, 0.004, h - 2 * WALL - 2 * FIT),
              bev - WALL * (math.sqrt(2) - 1) - FIT)
    cut(lip, box("rebaixo vazio", (0, split - 0.002, 0), (w - 2 * WALL - 0.0032, 0.01, h - 2 * WALL - 0.0032),
                 bev - 0.0025))
    union(shell, lip)
    export(shell, "cabeca", "cabeca_frente", report,
           "Imprimir com a frente do visor na mesa. Telas entram por trás no bolso; lente fina de acrílico opcional.")
    export(rear, "cabeca", "cabeca_traseira", report,
           "Imprimir com a abertura para cima. O servo de yaw entra no berço com o disco para baixo.")
    return [shell, rear]


# ---------------------------------------------------------------- pescoço e suportes


def neck_pieces(report: dict) -> list:
    N = P["neck"]
    xh = N["radius"] + 0.004              # face de fora do disco dos servos do pescoço (+x)
    xi = xh - S["horn_thickness"] - S["height"] - 0.0005  # face de trás do servo (eixo traseiro), com 0,5 mm de folga
    nb, nt = Vector((0, *N["base"])), Vector((0, *N["top"]))
    t = 0.003

    # Pescoço: garfo no servo da base, coluna e berço do servo de acenar no topo.
    top_bot = nt.z - S["width"] / 2 - FIT - 0.0025
    bar_z = nb.z + 0.02  # base da coluna: longe o bastante do corpo do servo para o pescoço girar
    fork_rect_y = (nb.y, nt.y + 0.002)
    plus = plate_hull("garfo +x", Vector((xh, nb.y, nb.z)), HORN_STS["r"] + 0.001, "x", t,
                      [(xh, y, z) for y in fork_rect_y for z in (bar_z, bar_z + t)])
    minus = plate_hull("garfo -x", Vector((xi - t, nb.y, nb.z)), 0.009, "x", t,
                       [(xi - t, y, z) for y in fork_rect_y for z in (bar_z, bar_z + t)])
    col_y = (nb.y, nt.y + 0.002)
    column = box("coluna", (((xh - 0.004) + (xi + 0.001)) / 2, sum(col_y) / 2, (bar_z + top_bot) / 2 + t / 2),
                 (xh - 0.004 - (xi + 0.001), col_y[1] - col_y[0], top_bot - bar_z))
    neck = union(plus, minus, column)
    neck.name = "pescoco"
    # berço do servo de acenar: fundo, trás e topo (as laterais ficam livres para o suporte da cabeça)
    along = N.get("head_pitch_along", 1)
    sy0 = nt.y + along * (S["length"] - S["shaft_from_end"])
    sy1 = nt.y - along * S["shaft_from_end"]
    y0, y1 = min(sy0, sy1) - FIT, max(sy0, sy1) + FIT
    z0, z1 = nt.z - S["width"] / 2 - FIT, nt.z + S["width"] / 2 + FIT
    x0, x1 = xi + 0.0005, xh - S["horn_thickness"] - 0.0005
    wall = 0.0025
    cradle = box("berco", ((x0 + x1) / 2, (y0 + y1) / 2 - wall / 2 * along, (z0 + z1) / 2),
                 (x1 - x0, y1 - y0 + wall, z1 - z0 + 2 * wall))
    cut(cradle, box("berco vazio", ((x0 + x1) / 2, (y0 + y1) / 2 + 0.002 * along, (z0 + z1) / 2),
                    (x1 - x0 + 0.01, y1 - y0 + 0.004, z1 - z0)))
    union(neck, cradle)
    cut(neck, horn_holes(Vector((xh + t / 2, nb.y, nb.z)), "x", 0.01),
        cyl("pino", Vector((xi - t / 2, nb.y, nb.z)), 0.0015 + FIT, 0.01, "x", 24),
        cyl("cabos", Vector(((xh + xi) / 2, nb.y + 0.012, (bar_z + top_bot) / 2)), 0.004, 0.06, "z", 24))
    export(neck, "pescoco", "pescoco", report,
           "Garfo no servo da base (disco em +x, pino no eixo traseiro em -x); no topo, o servo de acenar entra de lado no berço.")

    # Suporte de roll: do servo de acenar até o microservo deitado embaixo da cabeça.
    parts = {sp["id"]: sp for sp in P["parts"]["list"]}
    R = parts["servo_roll"]
    rc, rs = Vector(R["center"]), Vector(R["size"])
    floor_z = rc.z - rs.z / 2 - FIT
    ry0, ry1 = rc.y - rs.y / 2, rc.y + rs.y / 2
    plate_rect = lambda x: [(x, y, z) for y in (ry0, ry1) for z in (floor_z - t, floor_z)]
    sp_plus = plate_hull("roll +x", Vector((xh, nt.y, nt.z)), HORN_STS["r"] + 0.001, "x", t, plate_rect(xh))
    sp_minus = plate_hull("roll -x", Vector((xi - t, nt.y, nt.z)), 0.009, "x", t, plate_rect(xi - t))
    floor = box("piso", ((xh + t + xi - t) / 2, (ry0 + ry1) / 2, floor_z - t / 2), (xh + t - (xi - t), ry1 - ry0, t))
    rx = rs.x / 2 + FIT
    walls = [box("parede", (sx * (rx + 0.001), (ry0 + ry1) / 2, rc.z), (0.002, ry1 - ry0, rs.z + 2 * FIT)) for sx in (-1, 1)]
    back = box("fundo", (0, ry0 - 0.001, rc.z), (2 * rx + 0.004, 0.002, rs.z + 2 * FIT))
    sup = union(sp_plus, sp_minus, floor, *walls, back)
    sup.name = "suporte_roll"
    cut(sup, horn_holes(Vector((xh + t / 2, nt.y, nt.z)), "x", 0.01),
        cyl("pino", Vector((xi - t / 2, nt.y, nt.z)), 0.0015 + FIT, 0.01, "x", 24))
    export(sup, "pescoco", "suporte_roll", report,
           "Aparafusa no disco do servo de acenar (+x) e gira no pino traseiro (-x); o microservo de roll deita no berço com o disco para a frente.")

    # Prato do yaw: do disco do microservo (frente) até o disco do servo de yaw embaixo da cabeça.
    H = P["head"]
    hc = Vector((0, *H["center"]))
    yaw = parts["servo_yaw"]
    shaft_local = Vector((0, yaw["center"][1] + yaw["size"][1] / 2 - S["shaft_from_end"], -H["size"][2] / 2))
    tilt = Matrix.Rotation(math.radians(H["tilt_deg"]), 4, "X")
    horn_c = hc + tilt @ shaft_local - (tilt @ Vector((0, 0, S["horn_thickness"])))
    face_y = ry1 + 0.003  # frente do disco do micro
    disc = plate_hull("prato frente", Vector((0, face_y, rc.z)), HORN_SCS["r"] + 0.002, "y", t,
                      [(x, face_y, horn_c.z - t) for x in (-0.012, 0.012)])
    top = cyl("prato yaw", horn_c - tilt @ Vector((0, 0, t / 2)), HORN_STS["r"] + 0.0015, t, "z", 48, rot=tilt)
    arm = box("braco", (0, (horn_c.y + face_y + t) / 2, horn_c.z - t / 2), (0.024, face_y + t - horn_c.y, t), rot=None)
    prato = union(disc, top, arm)
    prato.name = "prato_yaw"
    cut(prato, horn_holes(Vector((0, face_y + t / 2, rc.z)), "y", 0.01, HORN_SCS),
        horn_holes(horn_c - tilt @ Vector((0, 0, t / 2)), "z", 0.01))
    export(prato, "pescoco", "prato_yaw", report,
           "Liga o disco do microservo de roll (frente) ao disco do servo de yaw da cabeça (em cima, inclinado como a cabeça).")

    # Base de bancada: segura o servo da base do pescoço em pé, sem o tronco.
    sy0 = nb.y - (S["length"] - S["shaft_from_end"])
    sy1 = nb.y + S["shaft_from_end"]
    bz0 = nb.z - S["width"] / 2 - FIT
    base = box("base", ((xh + xi) / 2 - 0.002, (sy0 + sy1) / 2, bz0 - 0.004 - 0.04), (0.08, 0.1, 0.008))
    pillar = box("pilar", ((xh - S["horn_thickness"] + xi) / 2, (sy0 + sy1) / 2, bz0 - 0.02 - 0.002),
                 (S["height"] + 0.006, S["length"] + 0.006, 0.036))
    cut(pillar, box("bolso", ((xh - S["horn_thickness"] + xi) / 2, (sy0 + sy1) / 2, bz0 + 0.004),
                    (S["height"] + 2 * FIT, S["length"] + 2 * FIT, 0.02)))
    bancada = union(base, pillar)
    bancada.name = "base_bancada"
    cut(bancada, *[cyl("furo mesa", Vector(((xh + xi) / 2 - 0.002 + sx * 0.032, (sy0 + sy1) / 2 + sy * 0.04, bz0 - 0.044)),
                       0.0018, 0.02, "z", 16) for sx in (-1, 1) for sy in (-1, 1)])
    export(bancada, "bancada", "base_bancada", report,
           "Protótipo da cabeça: segura o servo da base do pescoço deitado de lado, com o disco em +x. 4 furos para parafusar na mesa.")
    P["_moving"] = {"pescoco": neck, "suporte_roll": sup}
    return [neck, sup, prato, bancada]


def antenna(report: dict) -> list:
    A = P["antenna"]
    rod = cyl("haste", Vector((0, 0, 0.004 + A["length"] / 2)), A["radius"] + 0.0005, A["length"], "z", 24)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=A["tip_radius"], location=(0, 0, 0.004 + A["length"]), segments=32, ring_count=16)
    tip = bpy.context.object
    hub = cyl("cubo", Vector((0, 0, 0.002)), HORN_SCS["r"] + 0.001, 0.004, "z", 32)
    ant = union(hub, rod, tip)
    ant.name = "antena"
    cut(ant, horn_holes(Vector((0, 0, 0.002)), "z", 0.01, HORN_SCS))
    export(ant, "cabeca", "antena", report, "Imprimir 2. A base aparafusa no disco do microservo; a ponta pode levar um LED de 3 mm.")
    return [ant]


# ---------------------------------------------------------------- quadril


def hip_pieces(report: dict) -> None:
    """Suportes da pelve (lado direito; o esquerdo sai espelhado).

    A: aparafusa no disco do yaw (em cima) e segura o servo de roll deitado.
    B: aparafusa no disco do roll (na frente) e segura o servo de pitch, deixando as
       laterais livres para as placas da coxa (disco por fora, pino por dentro)."""
    L = P["leg"]
    HS = L["hip_stack"]
    hip = Vector((L["hip_x"], L["hip"][0], L["hip"][1]))
    out = Vector((1, 0, 0))
    t, w = 0.003, 0.0025
    # servo de yaw: disco para baixo em yaw_at
    yaw_at = hip + Vector((0, *HS["yaw_horn"]))
    # servo de roll: disco para a frente em roll_at, corpo para fora
    roll_at = hip + Vector((0, *HS["roll_horn"]))
    ry0 = roll_at.y - S["horn_thickness"] - S["height"]
    ry1 = roll_at.y - S["horn_thickness"]
    rx0 = roll_at.x - S["shaft_from_end"]
    rx1 = roll_at.x + S["length"] - S["shaft_from_end"]
    rz0, rz1 = roll_at.z - S["width"] / 2, roll_at.z + S["width"] / 2
    # servo de pitch: disco para fora no eixo da coxa, corpo para trás
    p_x0 = hip.x - S["height"] / 2
    p_x1 = hip.x + S["height"] / 2
    py0 = hip.y - (S["length"] - S["shaft_from_end"])
    py1 = hip.y + S["shaft_from_end"]
    pz0, pz1 = hip.z - S["width"] / 2, hip.z + S["width"] / 2

    # --- A: yaw -> roll
    top_z0 = rz1 + FIT + 0.0005
    BR = HS.get("bearing")  # v8.3: cubo que passa pelo rolamento do yaw, entre a placa e o disco
    hub_h = BR["w"] + 0.001 if BR else 0.0
    top_z1 = yaw_at.z - 0.0005 - hub_h
    plate = box("A topo", ((rx0 + rx1) / 2, (ry0 + ry1) / 2 - w / 2, (top_z0 + top_z1) / 2),
                (rx1 - rx0 + 2 * (FIT + w), ry1 - ry0 + w + FIT, top_z1 - top_z0))
    disc = cyl("A disco", Vector((yaw_at.x, yaw_at.y, (top_z0 + top_z1) / 2)), HORN_STS["r"] + 0.0015, top_z1 - top_z0, "z", 48)
    walls = [
        box("A fundo", ((rx0 + rx1) / 2, ry0 - FIT - w / 2, (rz0 + top_z0) / 2), (rx1 - rx0 + 2 * (FIT + w), w, top_z0 - rz0)),
        box("A dentro", (rx0 - FIT - w / 2, (ry0 + ry1) / 2, (rz0 + top_z0) / 2), (w, ry1 - ry0, top_z0 - rz0)),
        box("A fora", (rx1 + FIT + w / 2, (ry0 + ry1) / 2, (rz0 + top_z0) / 2), (w, ry1 - ry0, top_z0 - rz0)),
    ]
    lips = [box("A trava", (x, (ry0 + ry1) / 2, rz0 + 0.0006), (0.0012 + w, ry1 - ry0, 0.0012))
            for x in (rx0 - FIT - w / 2 + 0.0006, rx1 + FIT + w / 2 - 0.0006)]
    extra = []
    if BR:
        extra.append(cyl("A cubo", Vector((yaw_at.x, yaw_at.y, (top_z1 + yaw_at.z - 0.0005) / 2)),
                         BR["id"] / 2 - 0.0001, yaw_at.z - 0.0005 - top_z1, "z", 64))
    A = union(plate, disc, *walls, *lips, *extra)
    A.name = "quadril_A"
    cut(A, horn_holes(Vector((yaw_at.x, yaw_at.y, (top_z0 + yaw_at.z) / 2)), "z", 0.03),
        cyl("cabos", Vector(((rx0 + rx1) / 2 + 0.01, (ry0 + ry1) / 2, top_z0)), 0.003, 0.02, "z", 16))

    # --- B: roll -> pitch
    fy0 = roll_at.y + 0.0002
    fy1 = fy0 + t
    bz0, bz1 = pz0 - FIT - t, pz1 + FIT + t
    front = plate_hull("B frente", Vector((roll_at.x, fy0, roll_at.z)), HORN_STS["r"] + 0.001, "y", t,
                       [(x, fy0, z) for x in (p_x0 + 0.001, p_x1 - 0.001) for z in (bz0, bz1)])
    by0 = py0 - FIT - w
    # a placa de cima é uma tira no meio: nas bordas ela bateria no servo de roll quando a perna gira
    topb = box("B cima", (hip.x, (by0 + fy1) / 2, pz1 + FIT + t / 2), (0.016, fy1 - by0, t))
    botb = box("B baixo", ((p_x0 + p_x1) / 2, (by0 + fy1) / 2, pz0 - FIT - t / 2), (p_x1 - p_x0 - 0.002, fy1 - by0, t))
    back = box("B tras", ((p_x0 + p_x1) / 2, by0 + w / 2, hip.z), (p_x1 - p_x0 - 0.002, w, bz1 - bz0))
    B = union(front, topb, botb, back)
    B.name = "quadril_B"
    cut(B, horn_holes(Vector((roll_at.x, fy0 + t / 2, roll_at.z)), "y", 0.01))

    # giro do roll: B (com o servo de pitch) em volta do eixo do roll, contra A e o servo de roll
    pitch_servo = box("pitch", (hip.x, (py0 + py1) / 2, hip.z), (S["height"], S["length"], S["width"]))
    roll_servo = box("roll", ((rx0 + rx1) / 2, (ry0 + ry1) / 2, roll_at.z), (S["length"], S["height"], S["width"]))
    moving = B.copy()
    moving.data = B.data.copy()
    bpy.context.scene.collection.objects.link(moving)
    union(moving, pitch_servo)
    rng = []
    for o in (A, roll_servo):
        rng.append(free_range_axis(moving, Vector((roll_at.x, 0, roll_at.z)), "Y", o))
    bpy.data.objects.remove(moving, do_unlink=True)
    bpy.data.objects.remove(roll_servo, do_unlink=True)
    # lado direito: rotação positiva em y leva o pé para dentro
    ins = min(r[0] for r in rng)
    outs = min(r[1] for r in rng)
    report.setdefault("_folgas", {})["quadril_roll_graus"] = {"para_dentro": ins, "para_fora": outs,
                                                            "pedido": {"para_dentro": HS["roll_range"][0], "para_fora": HS["roll_range"][1]},
                                                            "nota": "Cada lado testado até 45°."}

    for o, name, note in ((A, "quadril_A", "Aparafusa por cima no disco do servo de yaw; o servo de roll entra deitado e trava nas abas de baixo."),
                          (B, "quadril_B", "Aparafusa no disco do servo de roll (frente) e abraça o servo de pitch por cima, por baixo e por trás.")):
        export(o, "quadril", f"{name}_dir", report, note + " Lado direito.")
        mir = o.copy()
        mir.data = o.data.copy()
        bpy.context.scene.collection.objects.link(mir)
        mir.data.transform(Matrix.Scale(-1, 4, (1, 0, 0)))
        mir.data.flip_normals()
        export(mir, "quadril", f"{name}_esq", report, note + " Lado esquerdo (espelhado).")


def free_range_axis(piece, pivot: Vector, axis: str, other) -> tuple[int, int]:
    from mathutils.bvhtree import BVHTree

    ov = [v.co.copy() for v in other.data.vertices]
    op = [list(f.vertices) for f in other.data.polygons]
    tree_o = BVHTree.FromPolygons(ov, op)
    pv = [v.co.copy() for v in piece.data.vertices]
    pp = [list(f.vertices) for f in piece.data.polygons]
    res = []
    for sign in (1, -1):
        free = 0
        for deg in range(0, 46):
            M = Matrix.Translation(pivot) @ Matrix.Rotation(math.radians(sign * deg), 4, axis) @ Matrix.Translation(-pivot)
            if BVHTree.FromPolygons([M @ v for v in pv], pp).overlap(tree_o):
                break
            free = deg
        res.append(free)
    return res[0], res[1]


# ---------------------------------------------------------------- folgas


def servo_box(horn_at: Vector, along: Vector):
    """Corpo do STS3215 com o disco em `horn_at`, eixo em +x, corpo indo para `along`."""
    axis = Vector((1, 0, 0))
    c = horn_at - axis * (S["horn_thickness"] + S["height"] / 2) + along * (S["length"] / 2 - S["shaft_from_end"])
    return box("servo", c, (S["height"], abs(along.y) * S["length"] + abs(along.z) * S["width"],
                            abs(along.y) * S["width"] + abs(along.z) * S["length"]))


def free_range(piece, pivot: Vector, servo) -> tuple[float, float]:
    """Até quantos graus, para cada lado, a peça gira em volta do eixo x sem tocar o servo."""
    from mathutils.bvhtree import BVHTree

    sv = [v.co.copy() for v in servo.data.vertices]
    sp = [list(f.vertices) for f in servo.data.polygons]
    tree_s = BVHTree.FromPolygons(sv, sp)
    pv = [v.co.copy() for v in piece.data.vertices]
    pp = [list(f.vertices) for f in piece.data.polygons]
    out = []
    for sign in (1, -1):
        free = 0
        for deg in range(0, 91):
            M = Matrix.Translation(pivot) @ Matrix.Rotation(math.radians(sign * deg), 4, "X") @ Matrix.Translation(-pivot)
            tree_p = BVHTree.FromPolygons([M @ v for v in pv], pp)
            if tree_p.overlap(tree_s):
                break
            free = deg
        out.append(free)
    return out[0], out[1]


def sweep_report(report: dict) -> None:
    N = P["neck"]
    xh = N["radius"] + 0.004
    nb, nt = Vector((0, *N["base"])), Vector((0, *N["top"]))
    along = Vector((0, N.get("head_pitch_along", 1), 0))
    s1 = servo_box(Vector((xh, nb.y, nb.z)), Vector((0, -1, 0)))
    s2 = servo_box(Vector((xh, nt.y, nt.z)), along)
    up, down = free_range(P["_moving"]["pescoco"], nb, s1)
    up2, down2 = free_range(P["_moving"]["suporte_roll"], nt, s2)
    report.setdefault("_folgas", {}).update({
        "pescoco_graus": {"para_tras": up, "para_frente": down},
        "acenar_graus": {"para_tras": up2, "para_frente": down2},
        "nota": "Giro livre de cada peça em volta do eixo do seu servo antes de encostar no corpo dele (90 = sem limite até 90°).",
    })
    for o in (s1, s2):
        bpy.data.objects.remove(o, do_unlink=True)


def preview(head: list, neck: list, ants: list) -> None:
    """Vista das peças montadas, com os servos em cinza escuro."""
    for o in bpy.data.objects:
        if o.name.startswith("quadril"):
            o.hide_render = True  # o quadril fica no tronco, fora desta vista
    H, N, A = P["head"], P["neck"], P["antenna"]
    hc = Vector((0, *H["center"]))
    tilt = Matrix.Rotation(math.radians(H["tilt_deg"]), 4, "X")
    for o in head:
        o.matrix_world = Matrix.Translation(hc) @ tilt
    for sx, o in zip((-1, 1), [ants[0], ants[0].copy()]):
        if o.name not in bpy.context.scene.collection.objects:
            bpy.context.scene.collection.objects.link(o)
        hub = Vector((sx * A["x"], A["hub"][0] - H["center"][0], H["size"][2] / 2))
        o.matrix_world = Matrix.Translation(hc) @ tilt @ Matrix.Translation(hub)
    xh = N["radius"] + 0.004
    servos = [servo_box(Vector((xh, N["base"][0], N["base"][1])), Vector((0, -1, 0))),
              servo_box(Vector((xh, N["top"][0], N["top"][1])), Vector((0, N.get("head_pitch_along", 1), 0)))]
    parts = {sp["id"]: sp for sp in P["parts"]["list"]}
    r = parts["servo_roll"]
    servos.append(box("micro", r["center"], r["size"]))
    y = parts["servo_yaw"]
    sy = box("yaw", y["center"], y["size"])
    sy.matrix_world = Matrix.Translation(hc) @ tilt
    servos.append(sy)

    def mat(name, rgb, rough=0.5):
        m = bpy.data.materials.new(name)
        m.use_nodes = True
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*rgb, 1)
        b.inputs["Roughness"].default_value = rough
        return m

    pla = mat("PLA", (0.85, 0.55, 0.32), 0.6)
    dark = mat("Servo", (0.05, 0.05, 0.06), 0.5)
    for o in head + neck + ants + [bpy.data.objects[n] for n in bpy.data.objects.keys() if n.startswith("antena")]:
        o.data.materials.clear()
        o.data.materials.append(pla)
    for o in servos:
        o.data.materials.append(dark)
    scene = bpy.context.scene
    for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            scene.render.engine = eng
            break
        except TypeError:
            continue
    scene.render.resolution_x, scene.render.resolution_y = 1400, 1000
    world = bpy.data.worlds.new("w")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.9, 0.9, 0.92, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.8
    scene.world = world
    sun = bpy.data.objects.new("sol", bpy.data.lights.new("sol", "SUN"))
    sun.data.energy = 3.5
    sun.rotation_euler = (math.radians(50), 0, math.radians(140))
    scene.collection.objects.link(sun)
    for name, loc in (("pecas_cabeca_3q", (0.32, 0.42, 0.48)), ("pecas_cabeca_lado", (0.5, 0.08, 0.36))):
        cam = bpy.data.objects.new(name, bpy.data.cameras.new(name))
        cam.data.lens = 55
        cam.location = loc
        d = Vector((0, 0.075, 0.33)) - Vector(loc)
        cam.rotation_mode = "QUATERNION"
        cam.rotation_quaternion = d.to_track_quat("-Z", "Y")
        scene.collection.objects.link(cam)
        scene.camera = cam
        scene.render.filepath = str(ROOT / "renders" / f"{name}.png")
        bpy.ops.render.render(write_still=True)


# ---------------------------------------------------------------- pé


def foot_pieces(report: dict) -> None:
    """Pé impresso (lado direito; o esquerdo sai espelhado): sola plana com o contorno do pé e
    uma bota que abraça a ponta de baixo do servo do tornozelo.

    O corpo do servo do tornozelo anda com o pé; o disco (por fora) e o eixo traseiro (por
    dentro) seguram as placas da canela. A bota fica entre as placas: por baixo, pela frente,
    por trás e por dentro do servo, e deixa a face do disco livre."""
    L = P["leg"]
    F = L["foot"]
    x = L["hip_x"]
    ankle = Vector((x, L["ankle"][0], L["ankle"][1]))
    knee = Vector((x, L["knee"][0], L["knee"][1]))
    axis = Vector((1, 0, 0))
    along = (knee - ankle)
    along = (along - axis * along.dot(axis)).normalized()
    side = axis.cross(along)
    e, Ls, W, H = S["shaft_from_end"], S["length"], S["width"], S["height"]
    w = 0.0025
    sole_t = 0.004  # v8.3 (30/11/2026): de 6 para 4 mm, mais 2 a 3 mm de TPU por baixo
    # sola: contorno elíptico do pé, fundo plano (a TPU da sola vai colada por baixo)
    fc = Vector((x, F["forward"], 0))
    ring = [fc + Vector((F["width"] / 2 * math.cos(a), F["length"] / 2 * math.sin(a), 0))
            for a in [2 * math.pi * i / 64 for i in range(64)]]
    sole = hull("sola", [p for q in ring for p in (q, q + Vector((0, 0, sole_t)))])
    # bota: casco convexo da ponta do servo (com parede) e de um retângulo no topo da sola
    def local(a_, b_, c_):  # coordenadas no servo: ao longo do eixo (x), ao longo do corpo, de lado
        return ankle + axis * a_ + along * b_ + side * c_
    xa0, xa1 = -H / 2 - FIT - w, H / 2 - 0.0005
    pts = [local(a_, b_, c_) for a_ in (xa0, xa1) for b_ in (-e - FIT - w, -e + 0.016) for c_ in (-W / 2 - FIT - w, W / 2 + FIT + w)]
    low = min(p.z for p in pts)
    foot_rect = [Vector((x + a_, y_, sole_t - 0.0005)) for a_ in (xa0, xa1)
                 for y_ in (min(p.y for p in pts), max(p.y for p in pts))]
    boot = hull("bota", pts + foot_rect)
    pe = union(sole, boot)
    pe.name = "pe"
    # alívio de peso: bolsões na sola (fundo de 1,2 mm, borda de 2,5 mm) fora da bota, e o
    # vão entre a sola e a ponta do servo dentro da bota (paredes de 2,5 mm)
    bx0, bx1 = min(p.x for p in pts) - 0.002, max(p.x for p in pts) + 0.002
    by0, by1 = min(p.y for p in pts) - 0.002, max(p.y for p in pts) + 0.002
    ring_in = [fc + Vector(((F["width"] / 2 - 0.0025) * math.cos(a), (F["length"] / 2 - 0.0025) * math.sin(a), 0))
               for a in [2 * math.pi * i / 64 for i in range(64)]]
    bolso = hull("bolsoes", [p for q in ring_in for p in (q + Vector((0, 0, 0.0012)), q + Vector((0, 0, sole_t + 0.001)))])
    cut(bolso, box("bota na sola", ((bx0 + bx1) / 2, (by0 + by1) / 2, sole_t / 2), (bx1 - bx0, by1 - by0, 0.02)))
    vao_top = low - 0.0025 + (ankle.z - e * along.z - low) * 0.0  # abaixo do ponto mais baixo da ponta do servo
    vao = box("vao bota", ((bx0 + bx1) / 2, (by0 + by1) / 2, (0.0012 + max(vao_top, 0.0042)) / 2 + 0.0006),
              (bx1 - bx0 - 0.009, by1 - by0 - 0.009, max(vao_top, 0.0042) - 0.0012))
    cut(pe, bolso, vao)
    case = box("caixa servo", ankle + axis * 0 + along * ((Ls - 2 * e) / 2 + 0.02),
               (H + 2 * FIT, Ls + 0.04, W + 2 * FIT), rot=Matrix((axis, along, side)).transposed().to_4x4())
    cut(pe, case)
    report.setdefault("_pe", {})["servo_mais_baixo_mm"] = round(low * 1000, 1)
    export(pe, "pe", "pe_dir", report,
           "Imprimir com a sola na mesa. A ponta de baixo do servo do tornozelo entra na bota; a face do disco "
           "fica livre para a placa da canela. Sola de TPU de 2 a 3 mm colada por baixo. Lado direito.")
    mir = pe.copy()
    mir.data = pe.data.copy()
    bpy.context.scene.collection.objects.link(mir)
    mir.data.transform(Matrix.Scale(-1, 4, (1, 0, 0)))
    mir.data.flip_normals()
    export(mir, "pe", "pe_esq", report, "Igual ao direito, espelhado. Lado esquerdo.")


# ---------------------------------------------------------------- tronco


def torso_pieces(report: dict) -> list:
    """Estrutura do tronco (v8.3): onde os servos de yaw e o da base do pescoço se prendem.

    - Duas sapatas, uma por lado, entre a placa do suporte A e o servo de yaw. Cada uma
      leva um rolamento (6804) por baixo: o cubo do suporte A gira nele e o disco do servo
      só transmite torque. Em cima, um berço localiza o servo; ele aparafusa pela ponta
      longe do eixo (os furos perto do eixo caem no vão do rolamento).
    - Duas travessas (frente e trás) ligam as sapatas, contornando a bateria no meio.
    - Uma torre na travessa da frente sobe até o servo da base do pescoço e o apoia por baixo,
      entre as placas do garfo do pescoço.
    Furos de fixação na carcaça e na bateria ficam para a v2, com as peças na mão."""
    L = P["leg"]
    HS = L["hip_stack"]
    BR = HS["bearing"]
    t = 0.0025
    pads, cutters = [], []
    sy0_all, sy1_all = [], []
    for sx in (-1, 1):
        x = sx * L["hip_x"]
        yaw_at = Vector((x, L["hip"][0] + HS["yaw_horn"][0], L["hip"][1] + HS["yaw_horn"][1]))
        hub_h = BR["w"] + 0.001
        z0 = yaw_at.z - 0.0005 - hub_h + 0.0005   # logo acima da placa do suporte A
        z1 = yaw_at.z + S["horn_thickness"] - 0.0003  # logo abaixo do corpo do servo
        r_out = BR["od"] / 2 + t
        sy0 = yaw_at.y - S["shaft_from_end"]       # corpo do servo: do eixo para a frente
        sy1 = yaw_at.y + S["length"] - S["shaft_from_end"]
        sy0_all.append(yaw_at.y - r_out)
        sy1_all.append(sy1 + FIT + t)
        pad = box(f"sapata {sx}", (x, (yaw_at.y - r_out + sy1 + FIT + t) / 2, (z0 + z1) / 2),
                  (2 * r_out - 0.0012, sy1 + FIT + t - (yaw_at.y - r_out), z1 - z0))  # mais estreita que o anel: sem faces tangentes
        ring = cyl(f"anel {sx}", Vector((x, yaw_at.y, (z0 + z1) / 2)), r_out, z1 - z0, "z", 64)
        # berço do servo: paredes em volta do corpo, 10 mm de altura
        hw = S["width"] / 2 + FIT
        bz0, bz1 = z1 - 0.001, z1 + 0.010  # entra 1 mm na sapata
        wy0 = yaw_at.y + S["horn_radius"] + 0.003  # paredes começam depois do vão do disco
        walls = [box(f"berco lado {sx}{k}", (x + k * (hw + t / 2), (wy0 + sy1 + FIT) / 2, (bz0 + bz1) / 2), (t, sy1 + FIT - wy0, bz1 - bz0))
                 for k in (-1, 1)]
        walls.append(box(f"berco ponta {sx}", (x, sy1 + FIT + t / 2, (bz0 + bz1) / 2), (2 * hw + 2 * t, t, bz1 - bz0)))
        pads.append(union(pad, ring, *walls))
        # rolamento por baixo, aba em cima com furo que deixa o disco girar
        cutters += [cyl(f"rolamento {sx}", Vector((x, yaw_at.y, z0 + BR["w"] / 2 - 0.0005)), BR["od"] / 2 + 0.0001, BR["w"] + 0.001, "z", 96),
                    cyl(f"vao disco {sx}", Vector((x, yaw_at.y, z1)), S["horn_radius"] + 0.0015, 0.02, "z", 64),
                    *[cyl(f"parafuso {sx}{k}", Vector((x + k * (S["width"] / 2 - 0.0035), sy1 - 0.0035, z1)), 0.0011, 0.02, "z", 16)
                      for k in (-1, 1)]]
    z0, z1 = pads[0].bound_box[0][2], 0.0
    zs = [v.co.z for v in pads[0].data.vertices]
    zf0 = min(zs) + 0.0003  # travessas um pouco acima do fundo das sapatas: sem faces coincidentes
    zf1 = zf0 + 0.006
    xin = L["hip_x"] + BR["od"] / 2 + t
    # travessas fora da bateria (na frente e atrás dela), na altura das sapatas
    bat = next(sp for sp in P["parts"]["list"] if sp["id"] == "bateria")
    bat_y0 = bat["center"][1] - bat["size"][1] / 2
    bat_y1 = bat["center"][1] + bat["size"][1] / 2
    y_front0 = max(max(sy1_all) - 0.008, bat_y1 + 0.0008)
    front = box("travessa frente", (0, y_front0 + 0.004, (zf0 + zf1) / 2), (2 * L["hip_x"], 0.008, zf1 - zf0))  # termina dentro das sapatas: a carcaça estreita na frente
    y_back = min(min(sy0_all) - 0.022, bat_y0 - 0.0008 - 0.008)
    back = box("travessa tras", (0, y_back + 0.004, (zf0 + zf1) / 2), (2 * xin, 0.008, zf1 - zf0))
    sides = [box(f"longarina {sx}", (sx * L["hip_x"], (y_back + min(sy0_all)) / 2 + 0.002, (zf0 + zf1) / 2),
                 (0.012, min(sy0_all) - y_back + 0.004, zf1 - zf0)) for sx in (-1, 1)]
    # torre do pescoço: do meio da travessa da frente até embaixo do servo da base
    N = P["neck"]
    nb = Vector((0, *N["base"]))
    xh = N["radius"] + 0.004
    sx0, sx1 = xh - S["horn_thickness"] - S["height"], xh - S["horn_thickness"]
    ny0, ny1 = nb.y - (S["length"] - S["shaft_from_end"]), nb.y + S["shaft_from_end"]
    nz0 = nb.z - S["width"] / 2 - FIT
    cx0, cx1 = sx0 + 0.0005, sx1 - 0.0005   # entre as placas do garfo
    tz0, tz1 = zf1 - 0.0012, nz0 - 0.0012
    tower = box("torre", ((cx0 + cx1) / 2, y_front0 + 0.004, (tz0 + tz1) / 2), (cx1 - cx0 - 0.0004, 0.008, tz1 - tz0))
    cradle = box("berco pescoco", ((cx0 + cx1) / 2, (ny0 + ny1) / 2, nz0 - t / 2), (cx1 - cx0, ny1 - ny0, t))
    # batente na ponta da frente do servo (atrás dele fica o computador)
    rear_wall = box("berco pescoco frente", ((cx0 + cx1) / 2, ny1 + FIT + t / 2, nz0 + 0.004), (cx1 - cx0, t, 0.008 + t))
    chassi = union(pads[0], pads[1], front, back, *sides, tower, cradle, rear_wall)
    chassi.name = "chassi"
    cut(chassi, *cutters, cyl("cabos", Vector((0, y_front0 + 0.004, (zf0 + zf1) / 2)), 0.004, 0.03, "y", 24))
    export(chassi, "tronco", "chassi", report,
           "v8.3. Imprimir com as sapatas na mesa (rolamentos 6804 entram por baixo, sob pressão). "
           "Medidas do servo e dos furos a conferir com as peças na mão.")
    return [chassi]


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    bpy.ops.wm.read_factory_settings(use_empty=True)
    report: dict = {}
    head = head_pieces(report)
    neck = neck_pieces(report)
    ants = antenna(report)
    sweep_report(report)
    hip_pieces(report)
    torso_pieces(report)
    foot_pieces(report)
    if "--render" in argv:
        preview(head, neck, ants)
    (OUT / "relatorio.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    for k, v in report.items():
        if k.startswith("_"):
            print(k, v)
            continue
        print(f"{k:<18} fechada={v['malha_fechada']!s:<5} {v['medidas_mm']} mm  {v['volume_cm3']} cm³")


main()
