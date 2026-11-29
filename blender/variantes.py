"""Monta variantes do corpo para o estudo de tamanho e de levantar.

    blender -b -P blender/variantes.py                  exporta todas para fit/variantes/*.json
    blender -b -P blender/variantes.py -- --render      e renderiza cada uma em pé

Cada variante é uma transformação do params.json (o original não muda). As peças compradas
(servos, placa, bateria, telas) NÃO encolhem: só o corpo em volta delas. Para cada uma,
grava os vértices de cada peça visível (o sim/estudo_corpo.py monta a física com eles) e
confere se as peças de dentro ainda cabem no tronco e na cabeça.
"""

from __future__ import annotations

import copy
import json
import sys
from itertools import combinations
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "fit" / "variantes"
src = (HERE / "fit_check.py").read_text().rsplit("\nmain()", 1)[0]
FC: dict = {"__name__": "fit_check", "__file__": str(HERE / "fit_check.py")}
exec(compile(src, str(HERE / "fit_check.py"), "exec"), FC)
BD = FC["BD"]
BASE = copy.deepcopy(BD["P"])
ANKLE_Z = BASE["leg"]["ankle"][1]


def scale(p: dict, s: float, head: bool) -> None:
    """Encolhe o corpo (alturas contadas a partir do tornozelo, que não muda)."""
    z = lambda v: round(ANKLE_Z + (v - ANKLE_Z) * s, 5)
    pt = lambda q: [round(q[0] * s, 5), z(q[1])]
    L, B = p["leg"], p["body"]
    for k in ("hip", "knee"):
        L[k] = pt(L[k])
    L["ankle"][0] = round(L["ankle"][0] * s, 5)
    L["hip_x"] = round(L["hip_x"] * s, 5)
    for k in ("length", "width", "forward"):
        L["foot"][k] = round(L["foot"][k] * s, 5)
    B["sections"] = [[round(a * s, 5), z(c), round(w * s, 5), round(h * s, 5)] for a, c, w, h in B["sections"]]
    B["bottom"] = z(B["bottom"])
    B["center"] = pt(B["center"])
    for k in ("base", "mid", "top"):
        p["neck"][k] = pt(p["neck"][k])
    p["charging"]["coil"]["forward"] *= s
    H = p["head"]
    H["center"] = pt(H["center"])
    p["antenna"]["hub"] = pt(p["antenna"]["hub"])
    if head:
        H["size"] = [round(v * s, 5) for v in H["size"]]
        H["visor"]["size"] = [round(v * s, 5) for v in H["visor"]["size"]]
    for sp in p["parts"]["list"]:
        c = sp["center"]
        if sp["frame"] == "body":
            sp["center"] = [round(c[0] * s, 5), round(c[1] * s, 5), z(c[2])]
        elif sp["frame"] == "free":
            sp["center"] = [c[0], round(c[1] * s, 5), z(c[2])]
        elif head:
            sp["center"] = [round(v * s, 5) for v in c]


def raise_torso(p: dict, dz: float) -> None:
    """Pelve baixa: o tronco, o pescoço e a cabeça sobem; quadril e pernas ficam."""
    B = p["body"]
    B["sections"] = [[a, c + dz, w, h] for a, c, w, h in B["sections"]]
    B["bottom"] += dz
    B["center"][1] += dz
    for k in ("base", "mid", "top"):
        p["neck"][k][1] += dz
    p["head"]["center"][1] += dz
    p["antenna"]["hub"][1] += dz
    for sp in p["parts"]["list"]:
        if sp["frame"] in ("body", "free"):
            sp["center"][2] += dz


def wide_hips(p: dict, x: float) -> None:
    p["leg"]["hip_x"] = x


def long_legs(p: dict, s: float) -> None:
    L = p["leg"]
    hip, knee, ankle = L["hip"], L["knee"], L["ankle"]
    new_knee = [ankle[0] + (knee[0] - ankle[0]) * s, ankle[1] + (knee[1] - ankle[1]) * s]
    new_hip = [new_knee[0] + (hip[0] - knee[0]) * s, new_knee[1] + (hip[1] - knee[1]) * s]
    dz, dy = new_hip[1] - hip[1], new_hip[0] - hip[0]
    L["knee"], L["hip"] = new_knee, new_hip
    L["ankle"] = ankle
    raise_torso(p, dz)
    p["body"]["sections"] = [[a + dy, c, w, h] for a, c, w, h in p["body"]["sections"]]


def knee_y(p: dict, y: float) -> None:
    """Joelho mais perto da linha do peso (quadril e tornozelo ficam; coxa e canela encurtam)."""
    p["leg"]["knee"][0] = y


# Variantes "joelho_*" partem do corpo atual (v8.2); as outras, do de antes da pelve baixa.
DO_ATUAL = ("joelho_",)

VARIANTES: dict[str, list] = {
    "atual": [],
    "pelve_baixa": [(raise_torso, 0.03)],
    "pelve_baixa_10": [(raise_torso, 0.01)],
    "pelve_baixa_20": [(raise_torso, 0.02)],
    "meio_aberto_20": [(wide_hips, 0.055), (raise_torso, 0.02)],
    "quadril_aberto": [(wide_hips, 0.078)],
    "aberto_baixo": [(wide_hips, 0.078), (raise_torso, 0.02)],
    "pernas_longas": [(long_legs, 1.25)],
    "menor_80": [(scale, 0.8, False)],
    "menor_80_aberto": [(scale, 0.8, False), (wide_hips, 0.065)],
    "menor_80_cabeca": [(scale, 0.8, True), (wide_hips, 0.065)],
    "joelho_45": [(knee_y, -0.045)],
    "joelho_40": [(knee_y, -0.040)],
    "joelho_35": [(knee_y, -0.035)],
    "joelho_40_pelve_1cm": [(knee_y, -0.040), (raise_torso, 0.01)],
    "joelho_35_pelve_1cm": [(knee_y, -0.035), (raise_torso, 0.01)],
}


def main() -> None:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    OUT.mkdir(parents=True, exist_ok=True)
    so = [a for a in argv if not a.startswith("--")]  # nomes pedidos; vazio = todas
    for name, ops in VARIANTES.items():
        if so and name not in so:
            continue
        P = BD["P"]
        fresh = copy.deepcopy(BASE)
        if name != "atual" and not name.startswith(DO_ATUAL):  # o estudo parte da v8.1
            raise_torso(fresh, -0.02)
        for op in ops:
            op[0](fresh, *op[1:])
        P.clear()
        P.update(fresh)
        BD["reset"]()
        BD["studio"]()
        parts = BD["build"]()
        rig = BD["rig"](parts)
        BD["set_arms"](False)
        bpy.context.view_layer.update()
        dg = bpy.context.evaluated_depsgraph_get()
        inner = {o.name for o in P["_inner"]}
        objs = [o for o in bpy.data.objects if o.type == "MESH" and o.parent == rig and not o.hide_render and o.name not in inner]
        out_objs = []
        for o in objs:
            verts, _ = FC["world_mesh"](o, dg)
            out_objs.append({"nome": o.name, "osso": o.parent_bone, "v": [[round(c, 5) for c in v] for v in verts]})
        # encaixe: cada peça de dentro cabe na sua carcaça e não atravessa outra
        scene = {o.name: o for o in bpy.data.objects if o.type == "MESH"}
        shells = {"body": [scene["Corpo"]], "head": [scene["Cabeca"], scene["Visor"]]}
        pl = {k: [FC["planes"](*FC["world_mesh"](o, dg)) for o in v] for k, v in shells.items()}
        real = [o for o in scene.values() if "part_id" in o]
        meta = {sp["id"]: sp for sp in P["parts"]["list"]}
        fora = []
        for o in real:
            sp = meta[o["part_id"]]
            if sp["frame"] == "free":
                continue
            vs, _ = FC["world_mesh"](o, dg)
            wall = 0.0 if sp.get("abertura") else FC["WALL"]
            worst = max(min(FC["outside_by"](v, p) for p in pl[sp["frame"]]) for v in vs) + wall
            if worst > 5e-4:
                fora.append([o["part_id"], round(worst * 1000, 1)])
        hits = []
        data = {o.name: (FC["world_mesh"](o, dg)[0], FC["planes"](*FC["world_mesh"](o, dg))) for o in real}
        for a, b in combinations(real, 2):
            va, pa = data[a.name]
            vb, pb = data[b.name]
            depth = FC["penetration"](va, vb, [n for _, n in pa + pb])
            if depth > 5e-4:
                hits.append([a["part_id"], b["part_id"], round(depth * 1000, 1)])
        top = max(v[2] for o in out_objs if o["osso"] == "head" for v in o["v"])
        (OUT / f"{name}.json").write_text(json.dumps({"nome": name, "leg": P["leg"], "neck": P["neck"], "head": P["head"],
                                                      "fora": fora, "colisoes": hits, "topo_cabeca": round(top, 4),
                                                      "objetos": out_objs}) + "\n")
        print(f"VAR {name:<18} topo {top * 1000:.0f} mm | não cabem: {fora} | colisões: {hits}")
        if "--render" in argv:
            BD["shot"](f"var_{name}", (0.55, 0.62, 0.42))


main()
