"""Soma o orçamento do Rémige a partir de itens.json e grava resumo.json.

    python3 orcamento/calcular.py
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
d = json.loads((HERE / "itens.json").read_text())
fx, tax = d["cambio"], d["imposto"]


def brl(it: dict, qtd: float) -> float:
    if "brl" in it:
        return it["brl"] * qtd
    mult = tax["ate_50"] if it["via"] == "aliexpress" else tax["fora_programa"]
    return it["usd"] * qtd * fx * mult


linhas, total, cabeca = [], 0.0, 0.0
for it in d["itens"]:
    full = 0.0 if it.get("so_cabeca") else brl(it, it["qtd"])
    head = brl(it, it["cabeca"]) if it["cabeca"] else 0.0
    total += full
    cabeca += head
    linhas.append({"item": it["item"], "qtd": it["qtd"], "robo_brl": round(full), "cabeca_brl": round(head),
                   "fonte": it["fonte"]})
res = {"cambio": fx, "robo_brl": round(total, -1), "cabeca_brl": round(cabeca, -1), "linhas": linhas}
(HERE / "resumo.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n")
for l in linhas:
    print(f"{l['item'][:52]:<52} {l['qtd']:>3}  R$ {l['robo_brl']:>5}  cabeça R$ {l['cabeca_brl']:>4}")
print(f"\nrobô completo: ~R$ {res['robo_brl']:.0f}    protótipo da cabeça: ~R$ {res['cabeca_brl']:.0f}")
