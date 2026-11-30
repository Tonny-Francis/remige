"""Massa e centro de massa de cada corpo do MuJoCo, de baixo para cima, a partir das peças.

    blender -b -P blender/pecas.py          (antes: os STL das peças impressas)
    blender -b -P blender/massas.py

Cada peça do render vai para o corpo do MuJoCo que a carrega (a mesma regra do
exportar_malhas.py) e entra com a massa de um destes jeitos:

- componente comprado (params.json → parts): a massa do catálogo;
- servo: STS3215 61 g (55 g da ficha + disco e parafusos), microservo 11 g; disco à parte, 3 g;
- peça impressa sólida (estrutura, suportes, pés, placas da coxa e da canela): volume × DENSIDADE;
- casca (tronco, cabeça, visor, cobertura do pescoço): área × parede × densidade do PETG;
- enfeites pequenos (grades, faixas, LED, aros): volume × DENSIDADE;
- cabos: um tanto fixo por corpo (CABOS).

Grava fit/massas.json: massa, centro de massa e inércia (em volta do centro de massa, nos
eixos do mundo) de cada corpo na pose de referência. O sim/gerar_mjcf.py usa esse arquivo.
TUDO AQUI É ESTIMATIVA até pesar as peças (experimento E1 da revisão de engenharia).
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
src = (HERE / "exportar_malhas.py").read_text().rsplit("\nmain()", 1)[0]
EM: dict = {"__name__": "exportar_malhas", "__file__": str(HERE / "exportar_malhas.py")}
exec(compile(src, str(HERE / "exportar_malhas.py"), "exec"), EM)
BD, P, body_of = EM["BD"], EM["P"], EM["body_of"]

PETG = 1270.0             # kg/m³, filamento sólido
DENSIDADE = 0.80 * PETG   # peça impressa com 3 a 4 perímetros e 25% de preenchimento [estimativa]
# v8.3 (30/11/2026): cascas do tronco e da cabeça de 1,8 para 1,3 a 1,4 mm, com nervuras (+10% de área)
# cabeça mais leve (30/11/2026): casca 1,2 mm, visor 1,2 mm, lente como casca fina de 1,5 mm
PAREDE = {"Corpo": 0.0013 * 1.10, "Cabeca": 0.0012 * 1.10, "Visor": 0.0012, "Lente": 0.0015, "Pescoco baixo": 0.0012, "Pescoco alto": 0.0012}
SERVO_STS, SERVO_MICRO, DISCO = 0.061, 0.011, 0.003
CABOS = {"tronco": 0.040, "pescoco": 0.006, "cabeca": 0.008}  # o resto dos cabos vai junto com os servos
CABOS_PERNA = 0.006  # por segmento da perna


def malha(o):
    dg = bpy.context.evaluated_depsgraph_get()
    me = o.evaluated_get(dg).to_mesh()
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.transform(o.matrix_world)
    o.evaluated_get(dg).to_mesh_clear()
    return bm


def massa_de(o) -> tuple[float, Vector, str]:
    """(massa em kg, centroide no mundo, como foi estimada)."""
    bm = malha(o)
    vs = [v.co.copy() for v in bm.verts]
    centro = sum(vs, Vector()) / max(len(vs), 1)
    n = o.name
    try:
        if "part_id" in o:
            sp = next(s for s in P["parts"]["list"] if s["id"] == o["part_id"])
            return sp["massa_g"] / 1000, centro, "catálogo"
        if n.startswith("Servo") and "disco" in n:
            return DISCO, centro, "disco"
        if n.startswith("Servo"):
            return SERVO_STS, centro, "servo"
        base = n.split(".")[0]
        if base in PAREDE:
            area = sum(f.calc_area() for f in bm.faces)
            return area * PAREDE[base] * PETG, centro, "casca"
        vol = abs(bm.calc_volume(signed=False))
        return vol * DENSIDADE, centro, "volume"
    finally:
        bm.free()


def main() -> None:
    BD["reset"]()
    parts = BD["build"]()
    BD["rig"](parts)
    BD["set_arms"](False)
    bpy.context.view_layer.update()
    pecas: dict[str, list] = defaultdict(list)
    for o in bpy.data.objects:
        if o.type != "MESH" or not o.parent:
            continue
        if o.hide_render and "part_id" not in o:
            continue  # braços desligados
        if o.name.startswith("Olho."):
            continue  # a imagem do olho no render; a tela entra pelo catálogo (part_id olho_*)
        body = body_of(o)
        if body is None:
            continue
        m, c, como = massa_de(o)
        # o microservo de inclinar a cabeça e os das antenas são peças do catálogo (part_id)
        bm = malha(o)
        vs = [v.co.copy() for v in bm.verts]
        bm.free()
        lo = Vector([min(v[i] for v in vs) for i in range(3)])
        hi = Vector([max(v[i] for v in vs) for i in range(3)])
        pecas[body].append((o.name, m, c, hi - lo, como))
    for body, extra in CABOS.items():
        pecas[body].append(("cabos", extra, sum((p[2] * p[1] for p in pecas[body]), Vector()) / max(sum(p[1] for p in pecas[body]), 1e-9), Vector((0.01, 0.01, 0.01)), "cabos"))
    for body in [b for b in pecas if b.startswith(("coxa", "canela", "pe_"))]:
        tot = sum(p[1] for p in pecas[body])
        c = sum((p[2] * p[1] for p in pecas[body]), Vector()) / tot
        pecas[body].append(("cabos", CABOS_PERNA, c, Vector((0.01, 0.01, 0.01)), "cabos"))
    out = {}
    for body, ps in sorted(pecas.items()):
        mt = sum(p[1] for p in ps)
        com = sum((p[2] * p[1] for p in ps), Vector()) / mt
        I = [[0.0] * 3 for _ in range(3)]
        for _, m, c, d, _ in ps:
            r = c - com
            box = [m / 12 * (d[1] ** 2 + d[2] ** 2), m / 12 * (d[0] ** 2 + d[2] ** 2), m / 12 * (d[0] ** 2 + d[1] ** 2)]
            for i in range(3):
                for j in range(3):
                    I[i][j] += m * ((r.length_squared if i == j else 0.0) - r[i] * r[j]) + (box[i] if i == j else 0.0)
        out[body] = {"massa_kg": round(mt, 4), "cm": [round(v, 5) for v in com],
                     "inercia": [[round(v, 8) for v in row] for row in I],
                     "pecas": [{"nome": n, "g": round(m * 1000, 1), "como": como} for n, m, _, _, como in sorted(ps, key=lambda p: -p[1])]}
    total = sum(v["massa_kg"] for v in out.values())
    (ROOT / "fit" / "massas.json").write_text(json.dumps({"_doc": "Estimativa de baixo para cima (blender/massas.py); "
                                                          "substituir pelos pesos medidos no E1.", "total_kg": round(total, 3),
                                                          "corpos": out}, ensure_ascii=False, indent=1) + "\n")
    print(f"MASSAS total {total:.3f} kg")
    for b, v in out.items():
        print(f"MASSAS {b:<14} {v['massa_kg'] * 1000:6.0f} g   cm {v['cm']}")


main()
