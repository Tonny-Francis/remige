"""Painel web do treino na GPU: 16 robôs andando (gravados na física da GPU) e os números.

    uv run --no-project --with numpy --with mujoco python gpu/painel/painel.py usuario@ip [chave.pem]

Roda no Mac: traz de 15 em 15 s os arquivos de gpu/saida da máquina (rsync por SSH, sem
abrir porta nenhuma nela) para gpu/saida/aws e serve a página em http://localhost:8765.
Sem o argumento do host, só mostra o que já está em gpu/saida/aws.
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import mujoco
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = ROOT / "gpu" / "saida" / "aws"
MESHES = ROOT / "sim" / "malhas"
PORT = int(os.environ.get("PORT", "8765"))
sync_state = {"quando": 0.0, "ok": False, "maquina": {}}
ROBOS, AVALIADORES = 4096, 128  # padrão do treinar_gpu.py
REMOTO = ("nvidia-smi --query-gpu=name,utilization.gpu,power.draw,temperature.gpu --format=csv,noheader,nounits;"
          " echo T=$(ps -eo etimes,args | grep 'treinar_gp[u]' | head -1 | awk '{print $1}');"
          " echo D=$(date -d \"$(shutdown --show 2>&1 | grep -oE '[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9:]{8} UTC')\" +%s)")


def maquina(texto: str) -> dict:
    out = {}
    for linha in texto.splitlines():
        if linha.startswith("T="):
            out["treino_s"] = int(linha[2:]) if linha[2:] else None
        elif linha.startswith("D="):
            out["desliga_em"] = int(linha[2:]) if linha[2:] else None
        elif linha.count(",") == 3:
            nome, uso, watts, temp = [c.strip() for c in linha.split(",")]
            out.update(gpu=nome, uso=float(uso), watts=float(watts), temp=float(temp))
    return out


def sync(host: str, key: str) -> None:
    files = [f"{host}:remige/gpu/saida/{n}" for n in ("progresso.csv", "politica_gpu.npz", "rollout.npz")]
    ssh = f"ssh -i {key} -o ConnectTimeout=10 -o BatchMode=yes"
    while True:
        r = [subprocess.run(["rsync", "-t", "-e", ssh, f, f"{DATA}/"], capture_output=True).returncode for f in files]
        sync_state["ok"] = r[0] == 0
        if sync_state["ok"]:
            sync_state["quando"] = time.time()
        s = subprocess.run([*ssh.split(), host, REMOTO], capture_output=True, text=True)
        sync_state["maquina"] = maquina(s.stdout) if s.returncode == 0 else {}
        time.sleep(8)


def refs() -> dict:
    m = mujoco.MjModel.from_xml_path(str(ROOT / "sim" / "remige_fisica.xml"))
    d = mujoco.MjData(m)
    mujoco.mj_kinematics(m, d)
    return {m.body(i).name: d.xpos[i].round(5).tolist() for i in range(m.nbody)}


REFS = refs()


def passos_mac() -> int | None:
    try:
        with np.load(ROOT / "gpu" / "pesos_iniciais.npz") as z:
            return json.loads(str(z["meta"]))["passos_no_mac"]
    except (OSError, KeyError):
        return None


PASSOS_MAC = passos_mac()


def estado() -> dict:
    out = {"progresso": [], "passos": None, "maquina_ok": sync_state["ok"],
           "atraso_s": round(time.time() - sync_state["quando"]) if sync_state["quando"] else None,
           "maquina": sync_state["maquina"], "robos": ROBOS, "avaliadores": AVALIADORES, "passos_mac": PASSOS_MAC,
           "agora": time.time()}
    p = DATA / "progresso.csv"
    if p.exists():
        out["progresso"] = list(csv.DictReader(p.open()))
    r = DATA / "rollout.npz"
    if r.exists():
        with np.load(r) as z:
            out["passos"] = int(z["passos"])
        out["versao"] = r.stat().st_mtime
    return out


def gravacao() -> dict:
    with np.load(DATA / "rollout.npz") as z:
        return {"passos": int(z["passos"]), "fps": float(z["fps"]), "corpos": [str(c) for c in z["corpos"]],
                "cmds": z["cmds"].round(3).tolist(), "pos": z["pos"].astype(float).round(4).tolist(),
                "quat": z["quat"].astype(float).round(4).tolist(), "caiu": z["done"].astype(int).tolist()}


class Servidor(ThreadingHTTPServer):
    request_queue_size = 128  # a página pede ~50 malhas de uma vez
    daemon_threads = True


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *a):  # silencioso
        pass

    def send(self, body: bytes, kind: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        try:
            if path in ("/", "/index.html"):
                self.send((HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/estado.json":
                self.send(json.dumps(estado()).encode(), "application/json")
            elif path == "/gravacao.json":
                self.send(json.dumps(gravacao()).encode(), "application/json")
            elif path == "/modelo.json":
                man = json.loads((MESHES / "manifesto.json").read_text())
                self.send(json.dumps({"malhas": man, "refs": REFS}).encode(), "application/json")
            elif path.startswith("/malhas/") and (MESHES / Path(path).name).is_file():
                self.send((MESHES / Path(path).name).read_bytes(), "model/stl")
            else:
                self.send_error(404)
        except FileNotFoundError:
            self.send_error(404)


def main() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    # o IP muda a cada máquina nova: passe no comando ou grave em gpu/painel/host.txt
    hostfile = HERE / "host.txt"
    host = sys.argv[1] if len(sys.argv) > 1 else (hostfile.read_text().strip() or None if hostfile.exists() else None)
    if host:
        key = sys.argv[2] if len(sys.argv) > 2 else str(Path.home() / "Downloads" / "remige.pem")
        threading.Thread(target=sync, args=(host, key), daemon=True).start()
    print(f"painel em http://localhost:{PORT}", flush=True)
    Servidor(("127.0.0.1", PORT), Handler).serve_forever()


main()
