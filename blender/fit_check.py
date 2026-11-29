"""Confere se as peças reais cabem no droid e se a base de carga passa entre as pernas.

    blender -b -P blender/fit_check.py            relatório no terminal + fit/relatorio.json
    blender -b -P blender/fit_check.py -- --render  também renderiza a vista por dentro

O que confere:
1. cada peça do params["parts"] fica dentro da carcaça (tronco ou cabeça), com folga de parede;
2. nenhuma peça encosta em outra, nem nos servos que ficam dentro do tronco e da cabeça;
3. sentada para carregar, a haste e o topo da base de carga não batem nas pernas;
   diz o raio máximo do topo da base (e, portanto, da bobina) que cabe ali.
"""

from __future__ import annotations

import json
import math
import sys
from itertools import combinations
from pathlib import Path

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

HERE = Path(__file__).resolve().parent
BODY = HERE.parent
WALL = 0.002      # parede da carcaça impressa
GAP = 0.001       # folga mínima entre peças
SIT_BELLY = 0.159  # altura da barriga sentada na base (igual à animação)
STEM_R = 0.008    # haste da base
MARGIN = 0.003    # folga de cada lado entre a base e as pernas

# Carrega o gerador sem rodar o main() dele.
src = (HERE / "build_droid.py").read_text().rsplit("\nmain()", 1)[0]
BD: dict = {"__name__": "build_droid", "__file__": str(HERE / "build_droid.py")}
exec(compile(src, str(HERE / "build_droid.py"), "exec"), BD)
P = BD["P"]


def world_mesh(o, dg):
    ev = o.evaluated_get(dg)
    me = ev.to_mesh()
    mw = o.matrix_world
    verts = [mw @ v.co for v in me.vertices]
    polys = [list(p.vertices) for p in me.polygons]
    ev.to_mesh_clear()
    return verts, polys


def planes(verts, polys):
    """Planos do casco convexo dos vértices, com a normal para fora.

    Refaz o casco (o chanfro deixa faces finas com normal instável)."""
    import bmesh

    bm = bmesh.new()
    for v in verts:
        bm.verts.new(v)
    bmesh.ops.convex_hull(bm, input=bm.verts)
    c = sum(verts, Vector()) / len(verts)
    out = []
    for f in bm.faces:
        if f.calc_area() < 1e-10:
            continue
        n = f.normal.copy()
        a = f.calc_center_median()
        if n.dot(a - c) < 0:
            n = -n
        out.append((a, n))
    bm.free()
    return out


def outside_by(v, pl) -> float:
    """Quanto o ponto passa da superfície (positivo = fora)."""
    return max(n.dot(v - a) for a, n in pl)


def penetration(va, vb, normals) -> float:
    """Eixos separadores (normais das faces): quanto um sólido convexo entra no outro.

    Negativo = há folga desse tamanho entre eles."""
    best = 1.0
    for n in normals:
        a = [n.dot(v) for v in va]
        b = [n.dot(v) for v in vb]
        best = min(best, min(max(a) - min(b), max(b) - min(a)))
    return best


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    BD["reset"]()
    BD["studio"]()
    parts = BD["build"]()
    rig = BD["rig"](parts)
    BD["set_arms"](False)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()

    objs = {o.name: o for o in bpy.data.objects if o.type == "MESH"}
    real = [o for o in objs.values() if "part_id" in o]
    shells = {"body": [objs["Corpo"]], "head": [objs["Cabeca"], objs["Visor"]]}  # o visor abriga os olhos
    frame_of = {sp["id"]: sp["frame"] for sp in P["parts"]["list"]}
    # Servos que ficam dentro de alguma carcaça (o resto fica à vista, por fora).
    shell_pl = {k: [planes(*world_mesh(o, dg)) for o in os_] for k, os_ in shells.items()}
    inner_servos = []
    for o in objs.values():
        if o.name.startswith("Servo") and "disco" not in o.name:
            vs, _ = world_mesh(o, dg)
            if any(outside_by(v, shell_pl["body"][0]) < 0 for v in vs):
                inner_servos.append(o)

    report = {"dentro": [], "colisoes": [], "base": {}}
    # 1. dentro da carcaça, com parede
    opening = {sp["id"] for sp in P["parts"]["list"] if sp.get("abertura")}
    for o in real:
        if frame_of[o["part_id"]] == "free":
            continue
        vs, _ = world_mesh(o, dg)
        wall = 0.0 if o["part_id"] in opening else WALL
        worst = max(min(outside_by(v, pl) for pl in shell_pl[frame_of[o["part_id"]]]) for v in vs) + wall
        report["dentro"].append({"peca": o["part_id"], "passa_mm": round(worst * 1000, 1), "ok": worst <= 1e-4})

    # 2. colisões (peças convexas: um vértice dentro do outro, ou faces que se cruzam)
    # Servos do pescoço e da cabeça também entram: ficam colados na cabeça e nas peças dela.
    neck_servos = [o for n, o in objs.items() if n in ("Servo pescoco", "Servo cabeca pitch") and o not in inner_servos]
    # os servos do quadril entram sempre, estejam eles dentro do tronco ou abaixo dele
    hip_servos = [o for n, o in objs.items() if n.startswith("Servo quadril") and "disco" not in n and o not in inner_servos]
    solids = real + inner_servos + neck_servos + hip_servos + [objs["Bobina"]]
    data = {}
    for o in solids:
        vs, ps = world_mesh(o, dg)
        data[o.name] = (vs, ps, planes(vs, ps), BVHTree.FromPolygons(vs, ps))
    for a, b in combinations(solids, 2):
        va, _, pla, _ = data[a.name]
        vb, _, plb, _ = data[b.name]
        depth = penetration(va, vb, [n for _, n in pla + plb])
        if depth > -GAP:
            report["colisoes"].append({"a": a.get("part_id", a.name), "b": b.get("part_id", b.name),
                                       "entra_mm": round(max(depth, 0) * 1000, 1),
                                       "folga_mm": round(max(-depth, 0) * 1000, 1)})

    # 2b. espaço de movimento do quadril: o yaw gira roll + pitch; o roll gira o pitch.
    L = P["leg"]
    HS = L["hip_stack"]
    static = real_body = [o for o in real if frame_of[o["part_id"]] == "body"]
    static = static + [objs["Bobina"]] + [objs[f"Servo quadril yaw.{sd}"] for sd in ("L", "R")]

    def moving(sd):
        return [objs[f"Servo quadril roll.{sd}"], objs[f"Servo quadril pitch.{sd}"]]

    def pose_verts(sd, yaw, roll):
        sx = -1 if sd == "L" else 1
        hip = Vector((sx * L["hip_x"], L["hip"][0], L["hip"][1]))
        yaw_c = hip + Vector((0, HS["yaw_horn"][0], 0))
        roll_c = hip + Vector((0, 0, HS["roll_horn"][1]))
        Ry = Matrix.Rotation(math.radians(yaw), 4, "Z")
        Rr = Matrix.Rotation(math.radians(sx * roll), 4, "Y")
        My = Matrix.Translation(yaw_c) @ Ry @ Matrix.Translation(-yaw_c)
        Mr = Matrix.Translation(roll_c) @ Rr @ Matrix.Translation(-roll_c)
        out = []
        for o in moving(sd):
            M = My @ (Mr if "pitch" in o.name else Matrix())
            vs = [M @ v for v in data[o.name][0]]
            out.append((o.name, vs, [(M.to_3x3() @ n).normalized() for _, n in data[o.name][2]]))
        return out

    R_y = HS["yaw_range"]
    r_in, r_out = HS["roll_range"]  # roll positivo leva a perna para dentro
    angles = [(y, r) for y in (-R_y, -R_y / 2, 0, R_y / 2, R_y) for r in (-r_out, 0, r_in)]
    worst = {}

    def note(a, b, depth, why):
        k = (a, b)
        if depth > worst.get(k, (-1, ""))[0]:
            worst[k] = (depth, why)

    for sd in ("L", "R"):
        for y, r in angles:
            for name, vs, ns in pose_verts(sd, y, r):
                for o in static:
                    d = penetration(vs, data[o.name][0], ns + [n for _, n in data[o.name][2]])
                    note(name, o.get("part_id", o.name), d, f"yaw {y:+.0f}°, roll {r:+.0f}°")
    ext = [(y, r) for y in (-R_y, 0, R_y) for r in (-r_out, 0, r_in)]
    for yl, rl in ext:
        left = pose_verts("L", yl, rl)
        for yr, rr in ext:
            for nl, vl, nsl in left:
                for nr, vr, nsr in pose_verts("R", yr, rr):
                    d = penetration(vl, vr, nsl + nsr)
                    note(nl, nr, d, f"esq yaw {yl:+.0f} roll {rl:+.0f}, dir yaw {yr:+.0f} roll {rr:+.0f}")
    report["movimento"] = {"faixas": {"yaw": R_y, "roll_dentro": r_in, "roll_fora": r_out},
                           "colisoes": [{"a": a, "b": b, "entra_mm": round(d * 1000, 1), "quando": w}
                                        for (a, b), (d, w) in sorted(worst.items(), key=lambda kv: -kv[1][0])
                                        if d > -GAP],
                           "menor_folga_mm": round(-max(d for d, _ in worst.values()) * 1000, 1)}

    # 3. sentada na base: corpo desce com os pés parados (IK, igual à animação)
    targets = {}
    for sd in ("L", "R"):
        foot = rig.pose.bones[f"foot.{sd}"]
        t = bpy.data.objects.new(f"Alvo.{sd}", None)
        bpy.context.scene.collection.objects.link(t)
        t.matrix_world = foot.bone.matrix_local.copy()
        ik = rig.pose.bones[f"shin.{sd}"].constraints.new("IK")
        ik.target, ik.chain_count = t, 2
        cr = foot.constraints.new("COPY_ROTATION")
        cr.target = t
        targets[sd] = t
    body = rig.pose.bones["body"]
    drop = SIT_BELLY - P["body"]["bottom"]
    body.location = body.bone.matrix_local.to_3x3().inverted() @ Vector((0, 0, drop))
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    coil = objs["Bobina"]
    axis = coil.matrix_world.translation.copy()
    belly_z = min(v.z for v in world_mesh(objs["Corpo"], dg)[0])
    pad_top = belly_z
    pad_bottom = pad_top - 0.012
    leg_names = [n for n, o in objs.items() if o.parent_bone and o.parent_bone.split(".")[0] in ("thigh", "shin", "foot")]
    stem_room, pad_room = 1.0, 1.0
    for n in leg_names:
        for v in world_mesh(objs[n], dg)[0]:
            d = math.hypot(v.x - axis.x, v.y - axis.y)
            if v.z < pad_bottom:
                stem_room = min(stem_room, d)
            elif v.z <= pad_top + 0.002:
                pad_room = min(pad_room, d)
    report["base"] = {
        "barriga_sentada_m": round(belly_z, 4),
        "eixo_bobina_xy": [round(axis.x, 4), round(axis.y, 4)],
        "espaco_haste_raio_mm": round(stem_room * 1000, 1),
        "haste_raio_mm": STEM_R * 1000,
        "haste_ok": stem_room - MARGIN >= STEM_R,
        "raio_max_topo_mm": round(min(pad_room, 1.0) * 1000 - MARGIN * 1000, 1) if pad_room < 1 else "sem perna na altura do topo",
        "bobina_raio_mm": P["charging"]["coil"]["radius"] * 1000,
    }

    out = BODY / "fit"
    out.mkdir(exist_ok=True)
    (out / "relatorio.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print("=== DENTRO DA CARCAÇA ===")
    for r in report["dentro"]:
        print(f"  {'ok ' if r['ok'] else 'FORA'} {r['peca']:<12} {r['passa_mm']:+.1f} mm")
    print("=== COLISÕES ===")
    for c in report["colisoes"] or [{"a": "nenhuma", "b": "", "entra_mm": 0}]:
        print(f"  {c['a']} x {c['b']}  entra {c['entra_mm']} mm" + (f", folga {c['folga_mm']} mm" if c.get('folga_mm') else ""))
    print(f"=== MOVIMENTO DO QUADRIL (yaw ±{report['movimento']['faixas']['yaw']}°, roll {report['movimento']['faixas']['roll_dentro']}° para dentro e {report['movimento']['faixas']['roll_fora']}° para fora) ===")
    for c in report["movimento"]["colisoes"] or [{"a": "nenhuma", "b": "", "entra_mm": 0, "quando": ""}]:
        print(f"  {c['a']} x {c['b']}  entra {c['entra_mm']} mm  ({c['quando']})")
    print(f"  menor folga: {report['movimento']['menor_folga_mm']} mm")
    print("=== BASE (sentada) ===")
    for k, v in report["base"].items():
        print(f"  {k}: {v}")

    if "--render" in argv:
        body.location = Vector()
        bpy.context.view_layer.update()
        for o in P["_shell"]:
            o.hide_render = True
        for o in P["_inner"] + inner_servos:
            o.hide_render = False
        BD["shot"]("pecas_por_dentro", (0.42, 0.5, 0.5))
        BD["shot"]("pecas_por_dentro_lado", (0.6, 0.02, 0.3))
        print("renders: pecas_por_dentro*.png")


main()
