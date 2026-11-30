"""Até onde cada junta gira na mecânica desenhada, antes de uma peça bater em outra.

    blender -b -P blender/curso_juntas.py

Gira cada junta sozinha (as outras na pose de referência) em passos de 2° e para no
primeiro toque entre uma peça que se move e uma parada. Pares que já se sobrepõem na pose
de referência (encaixes do desenho) são ignorados. Confere também as poses agachadas que
servem para levantar. Sinais iguais aos do simulador (sim/remige.xml).

Limites: as peças são as do render (sem fios, parafusos nem os suportes impressos), então
o curso real tende a ser MENOR que o medido aqui. Grava fit/curso_juntas.json.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
src = (HERE / "build_droid.py").read_text().rsplit("\nmain()", 1)[0]
BD: dict = {"__name__": "build_droid", "__file__": str(HERE / "build_droid.py")}
exec(compile(src, str(HERE / "build_droid.py"), "exec"), BD)
P = BD["P"]
STEP = 2
SHRINK = 0.0006  # encolhe cada peça 0,6 mm: encostar de leve não conta


def mesh(o, dg):
    ev = o.evaluated_get(dg)
    me = ev.to_mesh()
    verts = [o.matrix_world @ v.co for v in me.vertices]
    polys = [list(p.vertices) for p in me.polygons]
    ev.to_mesh_clear()
    c = sum(verts, Vector()) / len(verts)
    verts = [v - (v - c).normalized() * min(SHRINK, (v - c).length) for v in verts]
    return verts, polys


def main() -> None:
    BD["reset"]()
    parts = BD["build"]()
    rig = BD["rig"](parts)
    BD["set_arms"](False)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    inner = {o.name for o in P["_inner"]}
    objs = {o.name: o for o in bpy.data.objects
            if o.type == "MESH" and o.parent == rig and o.name not in inner and not o.hide_render}  # sem os braços desligados
    data = {n: mesh(o, dg) for n, o in objs.items()}
    bone = {n: o.parent_bone for n, o in objs.items()}

    L, N, H = P["leg"], P["neck"], P["head"]
    HS = L["hip_stack"]
    X, Y, Z = Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))

    def leg_chain(sd: str):
        """[(nome, pivô, eixo, peças que ESTA junta move)] do quadril ao pé."""
        sx = -1 if sd == "L" else 1
        x = sx * L["hip_x"]
        hip = Vector((x, *L["hip"]))
        yaw_c = Vector((x, L["hip"][0] + HS["yaw_horn"][0], L["hip"][1]))
        roll_c = Vector((x, L["hip"][0], L["hip"][1] + HS["roll_horn"][1]))
        own = lambda b: {n for n in objs if bone[n] == b}
        foot, shin, thigh = own(f"foot.{sd}"), own(f"shin.{sd}"), own(f"thigh.{sd}")
        pitch_servo = {n for n in objs if n.startswith(f"Servo quadril pitch.{sd}")}
        roll_servo = {n for n in objs if n.startswith(f"Servo quadril roll.{sd}")}
        thigh -= pitch_servo
        c4 = foot
        c3 = c4 | shin
        c2 = c3 | thigh
        c1 = c2 | pitch_servo
        c0 = c1 | roll_servo
        return [("hip_yaw", yaw_c, Z, c0), ("hip_roll", roll_c, Y * sx, c1), ("hip_pitch", hip, X, c2),
                ("knee", Vector((x, *L["knee"])), X, c3), ("ankle", Vector((x, *L["ankle"])), X, c4)]

    head = {n for n in objs if bone[n] in ("head", "acenar", "roll_cabeca") or bone[n].startswith("antenna")}
    neck2 = {n for n in objs if bone[n] == "neck2"}
    neck = {n for n in objs if bone[n] == "neck"}
    neck_chain = [("neck_pitch", Vector((0, *N["base"])), X, neck | neck2 | head),
                  ("head_pitch", Vector((0, *N["top"])), -X, head)]

    def rot(pivot, axis, deg):
        return Matrix.Translation(pivot) @ Matrix.Rotation(math.radians(deg), 4, axis) @ Matrix.Translation(-pivot)

    def tree(name, M=None):
        v, p = data[name]
        return BVHTree.FromPolygons([M @ q for q in v] if M else v, p)

    rest = {}
    static_cache = {n: tree(n) for n in objs}

    def touching(moved: dict[str, Matrix]) -> list[tuple[str, str]]:
        """Pares (movida, outra) que se tocam e não se tocavam na referência."""
        trees = {n: (tree(n, M) if M != Matrix() else static_cache[n]) for n, M in moved.items()}
        hits = []
        names = list(moved)
        others = [n for n in objs if n not in moved]
        for a in names:
            for b in others + [n for n in names if n > a and moved[n] != moved[a]]:
                key = frozenset((a, b))
                if key not in rest:
                    rest[key] = bool(static_cache[a].overlap(static_cache[b]))
                if rest[key]:
                    continue
                if trees[a].overlap(trees.get(b, static_cache[b])):
                    hits.append((a, b))
        return hits

    report: dict = {"juntas": {}, "poses": {}}
    for chain in (leg_chain("L"), neck_chain):
        for name, pivot, axis, moving in chain:
            out = {}
            for sign, label in ((1, "mais"), (-1, "menos")):
                free, why = 150, None
                for deg in range(STEP, 151, STEP):
                    M = rot(pivot, axis, sign * deg)
                    h = touching({n: M for n in moving})
                    if h:
                        free, why = deg - STEP, f"{h[0][0]} x {h[0][1]}"
                        break
                out[label] = {"livre_graus": free, "bate": why}
            report["juntas"][name] = out
            print(f"{name:<11} +{out['mais']['livre_graus']:>3}° ({out['mais']['bate']})")
            print(f"{'':<11} -{out['menos']['livre_graus']:>3}° ({out['menos']['bate']})")

    # poses agachadas com o peso sobre os pés (do estudo de levantar), as duas pernas juntas
    poses = {"agachada_limites_atuais": (-19, 103, -44), "agachada_curso_amplo": (-49, 116, -84)}
    for pname, (hp, kn, an) in poses.items():
        moved = {}
        for sd in ("L", "R"):
            ch = {c[0]: c for c in leg_chain(sd)}
            Mh = rot(ch["hip_pitch"][1], X, hp)
            Mk = Mh @ rot(ch["knee"][1], X, kn)
            Ma = Mk @ rot(ch["ankle"][1], X, an)
            for n in ch["hip_pitch"][3]:
                moved[n] = Ma if n in ch["ankle"][3] else Mk if n in ch["knee"][3] else Mh
        hits = touching(moved)
        report["poses"][pname] = {"angulos": {"hip_pitch": hp, "knee": kn, "ankle": an},
                                  "toques": [f"{a} x {b}" for a, b in hits]}
        print(f"pose {pname} (quadril {hp}, joelho {kn}, tornozelo {an}): {len(hits)} toques")
        for a, b in hits[:8]:
            print(f"    {a} x {b}")

    (ROOT / "fit").mkdir(exist_ok=True)
    (ROOT / "fit" / "curso_juntas.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


main()
