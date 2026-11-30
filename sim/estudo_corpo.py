"""Compara variantes do corpo: curso das juntas, caminho para levantar e esforço dos servos.

    blender -b -P blender/variantes.py
    uv run --no-project --with mujoco --with numpy python -I sim/estudo_corpo.py

Método, e os seus limites:
- colisão pelas peças do desenho (cada peça como casco convexo, no MuJoCo);
- no plano de lado, as duas pernas iguais e os pés sempre planos no chão;
- parado a cada passo (sem impulso nem dinâmica): um caminho é uma sequência de poses em
  que o peso fica sobre os pés, ou sobre os pés e o tronco/cabeça encostados;
- o torque é o estático, sem o peso das próprias pernas; "levantar" real pede folga acima;
- começa já com os pés no chão: levar os pés até lá deitado não é conferido; de lado, nada.
Um caminho aqui quer dizer "a geometria permite", não "vai conseguir no robô".
"""

from __future__ import annotations

import heapq
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import mujoco
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "fit" / "variantes"
TORQUE_MAX = 1.9  # N·m, STS3215 a 7,4 V (catálogo)
G = 9.81
# massas (kg) do modelo atual; o tronco inclui os servos da pelve
MASSA = {"tronco": 0.0, "coxa": 0.0, "canela": 0.0, "pe": 0.0, "pescoco": 0.0, "cabeca": 0.0}
IMPRESSO = 0.35  # kg de plástico, que encolhe com a área
PASSO = {"p": 5, "h": 8, "k": 8}
NECK = (-90, -45, 0, 45)


def massas_base() -> dict:
    m = mujoco.MjModel.from_xml_path(str(ROOT / "sim" / "remige_fisica.xml"))
    g = lambda *n: float(sum(m.body_mass[m.body(x).id] for x in n))
    return {"tronco": g("tronco", "pelve_yaw_L", "pelve_yaw_R", "pelve_roll_L", "pelve_roll_R"),
            "coxa": g("coxa_L"), "canela": g("canela_L"), "pe": g("pe_L"),
            "pescoco": g("pescoco", "acenar", "roll_cabeca"), "cabeca": g("cabeca")}


class Corpo:
    def __init__(self, name: str):
        d = json.loads((DIR / f"{name}.json").read_text())
        self.info = d
        L, N = d["leg"], d["neck"]
        piv = {"tronco": np.zeros(3)}
        for sd, sx in (("L", -1), ("R", 1)):
            x = sx * L["hip_x"]
            piv[f"coxa_{sd}"] = np.array([x, *L["hip"]])
            piv[f"canela_{sd}"] = np.array([x, *L["knee"]])
            piv[f"pe_{sd}"] = np.array([x, *L["ankle"]])
        piv["pescoco"], piv["cabeca"] = np.array([0, *N["base"]]), np.array([0, *N["top"]])
        parent = {"pescoco": "tronco", "cabeca": "pescoco"}
        for sd in "LR":
            parent.update({f"coxa_{sd}": "tronco", f"canela_{sd}": f"coxa_{sd}", f"pe_{sd}": f"canela_{sd}"})
        geoms: dict[str, list] = {b: [] for b in piv}
        for o in d["objetos"]:
            n, b = o["nome"], o["osso"]
            if n.startswith("Servo quadril"):
                body = "tronco"
            elif b.startswith(("thigh", "shin", "foot")):
                kind, sd = b.split(".")
                body = {"thigh": "coxa", "shin": "canela", "foot": "pe"}[kind] + f"_{sd}"
            elif b in ("neck", "neck2") or n.startswith("Servo cabeca pitch"):
                body = "pescoco"
            elif b in ("head", "acenar", "roll_cabeca") or b.startswith("antenna"):
                body = "cabeca"
            else:
                body = "tronco"
            if n.startswith(("Antena", "Ponta da antena", "Base da antena")):
                continue  # antenas não contam: dobram
            v = np.array(o["v"]) - piv[body]
            if np.linalg.svd(v - v.mean(0), compute_uv=False)[-1] < 5e-4:
                continue  # discos sem espessura (telas, LEDs): não colidem
            geoms[body].append(v)
        assets, bodies, names = [], {}, {}
        for b, lst in geoms.items():
            xml = ""
            for i, v in enumerate(lst):
                mid = f"{b}_{i}"
                assets.append(f'<mesh name="{mid}" vertex="{" ".join(f"{c:.5f}" for c in v.ravel())}"/>')
                xml += f'<geom name="{mid}" type="mesh" mesh="{mid}"/>'
            bodies[b] = xml

        def tree(b: str) -> str:
            pos = piv[b] - piv.get(parent.get(b, ""), np.zeros(3)) if b != "tronco" else np.zeros(3)
            joint = '<freejoint name="raiz"/>' if b == "tronco" else f'<joint name="{b}" axis="1 0 0"/>'
            kids = "".join(tree(c) for c, p in parent.items() if p == b)
            return f'<body name="{b}" pos="{pos[0]:.5f} {pos[1]:.5f} {pos[2]:.5f}">{joint}<inertial pos="0 0 0" mass="0.1" diaginertia="1e-4 1e-4 1e-4"/>{bodies[b]}{kids}</body>'

        xml = (f'<mujoco><compiler angle="radian"/><option><flag filterparent="disable"/></option>'
               f'<asset>{"".join(assets)}</asset><worldbody>{tree("tronco")}</worldbody></mujoco>')
        self.m = mujoco.MjModel.from_xml_string(xml)
        self.d = mujoco.MjData(self.m)
        m = self.m
        self.body_of = [m.body(m.geom_bodyid[g]).name for g in range(m.ngeom)]
        self.verts = [m.mesh_vert[m.mesh_vertadr[m.geom_dataid[g]]:m.mesh_vertadr[m.geom_dataid[g]] + m.mesh_vertnum[m.geom_dataid[g]]] for g in range(m.ngeom)]
        self.piv = piv
        self.feet = [g for g, b in enumerate(self.body_of) if b.startswith("pe_")]
        self.upper = [g for g, b in enumerate(self.body_of) if b in ("tronco", "pescoco", "cabeca")]
        self.legs = [g for g, b in enumerate(self.body_of) if b.startswith(("coxa", "canela"))]
        self.q = {m.joint(j).name: m.jnt_qposadr[j] for j in range(m.njnt)}
        # massas desta variante
        s = 0.8 if name.startswith("menor_80") else 1.0
        base = massas_base()
        base["tronco"] -= IMPRESSO * (1 - s * s)
        if name == "pernas_longas":
            base["coxa"] += 0.008
            base["canela"] += 0.008
        self.mass = {b: base[b.split("_")[0]] for b in piv}
        self.total = sum(self.mass.values())
        # centro de massa local de cada corpo: média dos centros das peças, no referencial do corpo
        self.pose(0, 0, 0, 0, 0)
        self.com_local = {}
        for b in piv:
            ids = [g for g, x in enumerate(self.body_of) if x == b]
            c = np.mean([self.world(g).mean(0) for g in ids], axis=0)
            i = m.body(b).id
            self.com_local[b] = self.d.xmat[i].reshape(3, 3).T @ (c - self.d.xpos[i])
        self.rest = self.pairs()

    def pose(self, p, h, k, a, n):
        d = self.d
        d.qpos[:] = self.m.qpos0
        half = math.radians(p) / 2
        d.qpos[3:7] = [math.cos(half), math.sin(half), 0, 0]
        for sd in "LR":
            d.qpos[self.q[f"coxa_{sd}"]] = math.radians(h)
            d.qpos[self.q[f"canela_{sd}"]] = math.radians(k)
            d.qpos[self.q[f"pe_{sd}"]] = math.radians(a)
        d.qpos[self.q["pescoco"]] = math.radians(n)
        mujoco.mj_kinematics(self.m, d)
        mujoco.mj_collision(self.m, d)

    def world(self, g):
        return self.verts[g] @ self.d.geom_xmat[g].reshape(3, 3).T + self.d.geom_xpos[g]

    def pairs(self, tol=-0.0008):
        return {(min(c.geom1, c.geom2), max(c.geom1, c.geom2)) for c in self.d.contact[:self.d.ncon] if c.dist < tol}

    def hits(self):
        return self.pairs() - self.rest

    def com(self):
        return sum(self.mass[b] * (self.d.xpos[self.m.body(b).id] + self.d.xmat[self.m.body(b).id].reshape(3, 3) @ self.com_local[b])
                   for b in self.mass) / self.total

    def evaluate(self, node):
        """(torque_Nm, tronco_apoiado) se a pose é possível e equilibrada; senão None."""
        p, h, k, n = node
        a = -(p + h + k)  # pé plano
        if abs(a) > 150:
            return None
        self.pose(p, h, k, a, n)
        if self.hits():
            return None
        sole = np.concatenate([self.world(g) for g in self.feet])
        z0 = sole[:, 2].min()
        por_corpo = {b: np.concatenate([self.world(g) for g in self.upper if self.body_of[g] == b]) for b in ("tronco", "pescoco", "cabeca")}
        upper = np.concatenate(list(por_corpo.values()))
        if upper[:, 2].min() < z0 - 0.008 or min(self.world(g)[:, 2].min() for g in self.legs) < z0 - 0.008:
            return None
        sole = sole[sole[:, 2] < z0 + 0.004]
        # pontos encostados no chão, com o corpo a que pertencem (define quais juntas fazem a força)
        touch_b = {b: v[v[:, 2] < z0 + 0.012] for b, v in por_corpo.items()}
        touch = np.concatenate(list(touch_b.values()))
        com = self.com()
        f0, f1 = sole[:, 1].min(), sole[:, 1].max()
        lo, hi = (min(f0, touch[:, 1].min()), max(f1, touch[:, 1].max())) if len(touch) else (f0, f1)
        if not lo + 0.003 <= com[1] <= hi - 0.003:
            return None
        joints = [self.d.xanchor[self.m.joint(f"{j}_L").id][1] for j in ("coxa", "canela", "pe")]
        ynb, ynt = (self.d.xanchor[self.m.joint(j).id][1] for j in ("pescoco", "cabeca"))
        apoios = []  # (y do ponto de apoio, juntas do pescoço que seguram essa força)
        for b, v in touch_b.items():
            if len(v):
                js = {"tronco": [], "pescoco": [ynb], "cabeca": [ynb, ynt]}[b]
                apoios += [(y, js) for y in (v[:, 1].min(), v[:, 1].mean(), v[:, 1].max())]
        W = self.total * G
        best = 1e9
        for yf in np.linspace(f0 + 0.004, f1 - 0.004, 7):
            for yt, pescoco in [(None, [])] + apoios:
                if yt is None:
                    if abs(com[1] - yf) > 0.006:
                        continue
                    F, y = W, com[1]
                else:
                    if abs(yf - yt) < 1e-4:
                        continue
                    share = (com[1] - yt) / (yf - yt)
                    if not 0 <= share <= 1:
                        continue
                    F, y = W * share, yf
                custo = max(F / 2 * abs(y - j) for j in joints)
                if yt is not None and pescoco:  # um servo só em cada junta do pescoço
                    custo = max(custo, max((W - F) * abs(yt - j) for j in pescoco))
                best = min(best, custo)
        if best > 1e8:
            return None
        return best, bool(len(touch))

    def path(self, start_pitch: tuple[int, int]):
        """Caminho de 'deitado' até 'em pé' que minimiza o maior torque. None se não há."""
        cache: dict = {}

        def ev(node):
            if node not in cache:
                cache[node] = self.evaluate(node)
            return cache[node]

        heap = []
        for p in range(start_pitch[0], start_pitch[1] + 1, PASSO["p"]):
            for h in range(-128, 129, PASSO["h"]):
                for k in range(-144, 145, PASSO["k"]):
                    for n in NECK:
                        r = ev((p, h, k, n))
                        if r and r[1]:
                            heapq.heappush(heap, (r[0], (p, h, k, n)))
        starts, seen, pai, melhor = len(heap), set(), {}, {}
        for custo, x in heap:
            melhor[x] = custo
        while heap:
            cost, node = heapq.heappop(heap)
            if node in seen:
                continue
            seen.add(node)
            p, h, k, n = node
            if abs(p) <= 10 and abs(h) <= 16 and abs(k) <= 16 and not cache[node][1]:
                trilha = [node]
                while trilha[-1] in pai:
                    trilha.append(pai[trilha[-1]])
                poses = [{"tronco": x[0], "quadril": x[1], "joelho": x[2], "tornozelo": -(x[0] + x[1] + x[2]),
                          "pescoco": x[3], "apoia_tronco_ou_cabeca": cache[x][1]} for x in trilha[::-1]]
                return {"torque_pico_nm": round(cost, 2), "inicios": starts, "caminho": poses}
            nb = []
            for d in (-1, 1):
                nb += [(p + d * PASSO["p"], h, k, n), (p, h + d * PASSO["h"], k, n), (p, h, k + d * PASSO["k"], n)]
                i = NECK.index(n) + d
                if 0 <= i < len(NECK):
                    nb.append((p, h, k, NECK[i]))
            for q in nb:
                if q in seen or abs(q[0]) > 115 or abs(q[1]) > 128 or abs(q[2]) > 144:
                    continue
                r = ev(q)
                if r:
                    novo = max(cost, r[0])
                    if novo < melhor.get(q, 1e9):
                        melhor[q], pai[q] = novo, node
                        heapq.heappush(heap, (novo, q))
        return {"torque_pico_nm": None, "inicios": starts, "alcancadas": len(seen)}

    def curso(self) -> dict:
        out = {}
        for nome, idx in (("quadril", 0), ("joelho", 1), ("tornozelo", 2)):
            lim = []
            for s in (1, -1):
                free = 150
                for deg in range(2, 151, 2):
                    q = [0, 0, 0]
                    q[idx] = s * deg
                    self.pose(0, *q, 0)
                    if self.hits():
                        free = deg - 2
                        break
                lim.append(s * free)
            out[nome] = [lim[1], lim[0]]
        return out


def estudo(name: str) -> dict:
    c = Corpo(name)
    r = c.evaluate((0, 0, 0, 0))
    out = {"nome": name, "massa_kg": round(c.total, 3), "altura_mm": round(c.info["topo_cabeca"] * 1000),
           "nao_cabem": c.info["fora"], "colisoes_internas": c.info["colisoes"], "curso_graus": c.curso(),
           "torque_em_pe_nm": None if r is None else round(r[0], 2),
           "de_brucos": c.path((-110, -75)), "de_costas": c.path((75, 110))}
    print(f"feito: {name}", file=sys.stderr, flush=True)
    return out


def main() -> None:
    nomes = sys.argv[1:] or [p.stem for p in sorted(DIR.glob("*.json"))]
    with ProcessPoolExecutor(8) as ex:
        res = list(ex.map(estudo, nomes))
    out = ROOT / "fit" / "estudo_corpo.json"
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n")

    def lev(x):
        t = x["torque_pico_nm"]
        return "não" if t is None else f"{t:.2f} N·m ({t / TORQUE_MAX:.0%})"

    print(f"{'variante':<18}{'altura':>7}{'massa':>7}  {'quadril':>10} {'joelho':>10}  {'em pé':>6}  {'de bruços':<18}{'de costas':<18} cabe")
    for r in res:
        c = r["curso_graus"]
        cabe = "sim" if not r["nao_cabem"] and not r["colisoes_internas"] else f"{len(r['nao_cabem'])} fora, {len(r['colisoes_internas'])} colisões"
        print(f"{r['nome']:<18}{r['altura_mm']:>5}mm{r['massa_kg']:>6.2f}  {c['quadril'][0]:>4}/{c['quadril'][1]:<4}  {c['joelho'][0]:>4}/{c['joelho'][1]:<4}  "
              f"{r['torque_em_pe_nm'] if r['torque_em_pe_nm'] is not None else '-':>6}  {lev(r['de_brucos']):<18}{lev(r['de_costas']):<18} {cabe}")


if __name__ == "__main__":
    main()
