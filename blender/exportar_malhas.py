"""Exporta as malhas do render (Blender) para a simulação: sim/malhas/*.stl + manifesto.json.

    blender -b -P blender/exportar_malhas.py

Cada peça visível do droid vai para o corpo do MuJoCo que a carrega (tronco, pelve,
coxa, canela, pé, pescoço, cabeça), agrupada por cor. As malhas saem no lugar da pose de
referência (coordenadas do mundo, em metros); o sim/gerar_mjcf.py encaixa cada uma no seu
corpo. São só visual: a física continua nas formas simples do modelo.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import bpy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "sim" / "malhas"

src = (HERE / "build_droid.py").read_text().rsplit("\nmain()", 1)[0]
BD: dict = {"__name__": "build_droid", "__file__": str(HERE / "build_droid.py")}
exec(compile(src, str(HERE / "build_droid.py"), "exec"), BD)
P = BD["P"]
PALETA = "areia_laranja"  # a preferida; as outras estão em params.json → palettes
P["colors"] = {**P["colors"], **P["palettes"][PALETA]}

# osso do Blender -> corpo do MuJoCo (sim/gerar_mjcf.py)
BONE = {
    "body": "tronco", "neck": "pescoco", "neck2": "pescoco", "acenar": "acenar", "roll_cabeca": "roll_cabeca",
    "head": "cabeca",
    "antenna.L": "cabeca", "antenna.R": "cabeca",
}
for sd in ("L", "R"):
    BONE[f"thigh.{sd}"] = f"coxa_{sd}"
    BONE[f"shin.{sd}"] = f"canela_{sd}"
    BONE[f"foot.{sd}"] = f"pe_{sd}"


def body_of(o) -> str | None:
    n = o.name
    for sd in ("L", "R"):  # na pelve, cada servo segue o estágio que o carrega
        if n.startswith(f"Servo quadril roll.{sd}"):
            return f"pelve_yaw_{sd}"
        if n.startswith(f"Servo quadril pitch.{sd}"):
            return f"pelve_roll_{sd}"
    if n.startswith("Servo cabeca pitch") and "disco" not in n:
        return "pescoco"
    for sd in ("L", "R"):  # suportes impressos do quadril (blender/pecas.py)
        if n.startswith(f"Suporte quadril A.{sd}"):
            return f"pelve_yaw_{sd}"
        if n.startswith(f"Suporte quadril B.{sd}"):
            return f"pelve_roll_{sd}"
    if n.startswith("Suporte roll"):
        return "acenar"
    if n.startswith("Prato yaw"):
        return "roll_cabeca"
    return BONE.get(o.parent_bone)


def color_of(o) -> list[float]:
    m = o.active_material
    if m is None:
        return [0.6, 0.6, 0.6, 1.0]
    if m.use_nodes:
        for node in m.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED":
                c = list(node.inputs["Base Color"].default_value)
                return [round(v ** (1 / 2.2), 3) for v in c[:3]] + [1.0]  # linear -> tela
            if node.type == "EMISSION":
                c = list(node.inputs["Color"].default_value)
                return [round(v ** (1 / 2.2), 3) for v in c[:3]] + [1.0]
    return [round(v, 3) for v in m.diffuse_color[:3]] + [1.0]


def main() -> None:
    BD["reset"]()
    parts = BD["build"]()
    BD["rig"](parts)
    BD["set_arms"](False)
    bpy.context.view_layer.update()
    groups: dict[tuple[str, str], list] = defaultdict(list)
    colors: dict[tuple[str, str], list[float]] = {}
    for o in bpy.data.objects:
        if o.type != "MESH" or o.hide_render or not o.parent:
            continue
        body = body_of(o)
        if body is None:
            continue
        key = (body, o.active_material.name if o.active_material else "sem")
        groups[key].append(o)
        colors[key] = color_of(o)
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob("*.stl"):
        f.unlink()
    manifest = []
    for i, ((body, mat), objs) in enumerate(sorted(groups.items())):
        name = f"{body}__{i:02d}"
        bpy.ops.object.select_all(action="DESELECT")
        for o in objs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = objs[0]
        bpy.ops.wm.stl_export(filepath=str(OUT / f"{name}.stl"), export_selected_objects=True,
                              global_scale=1.0, apply_modifiers=True, ascii_format=False)
        manifest.append({"arquivo": f"{name}.stl", "corpo": body, "material": mat, "rgba": colors[(body, mat)]})
    (OUT / "manifesto.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")
    print(f"{len(manifest)} malhas em {OUT.relative_to(ROOT)}")


main()
