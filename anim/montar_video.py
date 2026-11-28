"""Mixa o som da animação e monta o vídeo final, tudo local.

    ../valentina/mac-tts/.venv/bin/python3 anim/montar_video.py [--paleta areia_laranja]

Lê anim/eventos.json (gravado pelo animar_sala.py) e junta:
- as falas da Valentina (anim/audio/*.wav), nos quadros em que ela fala;
- bipes de droid sintetizados aqui (sem custo, sem serviço externo);
- um zumbido curto dos servos a cada passo e um ruído de ambiente de sala.
Depois o ffmpeg junta os quadros (renders/sala/quadros_<paleta>) com o som.
"""

from __future__ import annotations

import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
BODY = HERE.parent
SR = 48000
rng = np.random.default_rng(7)


def load(path: Path) -> np.ndarray:
    with wave.open(str(path)) as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    if sr != SR:
        t_old = np.arange(len(x)) / sr
        t_new = np.arange(int(len(x) * SR / sr)) / SR
        x = np.interp(t_new, t_old, x).astype(np.float32)
    return x


def env_adsr(n: int, a=0.01, r=0.06) -> np.ndarray:
    e = np.ones(n, dtype=np.float32)
    na, nr = max(1, int(a * SR)), max(1, int(r * SR))
    e[:na] = np.linspace(0, 1, na)
    e[-nr:] *= np.linspace(1, 0, nr)
    return e


def chirp(f0: float, f1: float, dur: float, vol=1.0, warble=0.0) -> np.ndarray:
    """Um "piu" de droid: tom com glide de frequência, um pouco de harmônico e trêmulo."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = np.geomspace(f0, f1, n) * (1 + warble * np.sin(2 * np.pi * 28 * t))
    ph = 2 * np.pi * np.cumsum(f) / SR
    x = np.sin(ph) + 0.25 * np.sin(2 * ph) + 0.08 * np.sign(np.sin(ph))
    return (x * env_adsr(n, 0.006, min(0.05, dur / 3)) * vol).astype(np.float32)


def seq(*parts) -> np.ndarray:
    out = []
    for p in parts:
        if isinstance(p, float):
            out.append(np.zeros(int(p * SR), dtype=np.float32))
        else:
            out.append(p)
    return np.concatenate(out)


BIPES = {
    "acorda": lambda: seq(chirp(600, 900, 0.09), 0.03, chirp(900, 1300, 0.08), 0.03, chirp(1300, 1900, 0.12, warble=0.02)),
    "pronta": lambda: seq(chirp(1200, 1500, 0.06), 0.02, chirp(1500, 2000, 0.07)),
    "oi": lambda: seq(chirp(1100, 1700, 0.08), 0.02, chirp(1700, 1200, 0.07), 0.02, chirp(1200, 2100, 0.12, warble=0.03)),
    "hm": lambda: seq(chirp(800, 760, 0.12), 0.04, chirp(760, 1500, 0.22, warble=0.015)),
    "feliz": lambda: seq(*[x for f in (1000, 1300, 1600, 2000, 2400) for x in (chirp(f, f * 1.25, 0.05), 0.015)]),
    "fraca": lambda: seq(chirp(1400, 900, 0.25, warble=0.02), 0.06, chirp(900, 420, 0.45, warble=0.03)),
    "encaixe": lambda: seq(click(), 0.05, chirp(700, 700, 0.18, vol=0.8), 0.02, chirp(1050, 1050, 0.25, vol=0.6)),
}


def click() -> np.ndarray:
    n = int(0.015 * SR)
    return (rng.standard_normal(n) * np.exp(-np.linspace(0, 8, n))).astype(np.float32)


def servo(dur=0.2) -> np.ndarray:
    """Zumbido curto de servo: ruído filtrado com um tom que sobe e desce."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 950 + 350 * np.sin(np.pi * t / dur)
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR)
    noise = np.convolve(rng.standard_normal(n), np.ones(12) / 12, mode="same")
    return ((0.5 * tone + 0.8 * noise) * env_adsr(n, 0.02, 0.06)).astype(np.float32)


def room_tone(n: int) -> np.ndarray:
    """Ar de sala: ruído rosado bem baixo, para o silêncio não soar digital."""
    white = rng.standard_normal(n).astype(np.float32)
    b = np.array([0.049922035, -0.095993537, 0.050612699, -0.004408786])
    a = np.array([1, -2.494956002, 2.017265875, -0.522189400])
    from_scipy = None
    y = np.zeros(n, dtype=np.float32)
    # filtro IIR simples (rosado), sem depender do scipy
    x1 = x2 = x3 = y1 = y2 = y3 = 0.0
    for i in range(0, n, 1):
        x0 = white[i]
        y0 = b[0] * x0 + b[1] * x1 + b[2] * x2 + b[3] * x3 - a[1] * y1 - a[2] * y2 - a[3] * y3
        y[i] = y0
        x3, x2, x1 = x2, x1, x0
        y3, y2, y1 = y2, y1, y0
    return y / (np.max(np.abs(y)) or 1)


def place(mix: np.ndarray, clip: np.ndarray, at_s: float, gain: float) -> None:
    i = int(at_s * SR)
    j = min(len(mix), i + len(clip))
    if i < len(mix):
        mix[i:j] += clip[: j - i] * gain


def main() -> None:
    a = sys.argv[1:]
    paleta = a[a.index("--paleta") + 1] if "--paleta" in a else "areia_laranja"
    ev = json.loads((HERE / "eventos.json").read_text())
    fps, fim = ev["fps"], ev["fim"]
    total = (fim + 1) / fps + 0.5
    mix = np.zeros(int(total * SR), dtype=np.float32)
    db = lambda d: 10 ** (d / 20)

    print("ambiente…")
    mix += room_tone(len(mix)) * db(-46)
    for f, kind, value in ev["eventos"]:
        t = f / fps
        if kind == "fala":
            place(mix, load(HERE / "audio" / f"{value}.wav"), t, db(-1))
        elif kind == "bipe" and value in BIPES:
            place(mix, BIPES[value](), t, db(-15))
        elif kind == "passo":
            place(mix, servo(), t, db(-30))
    # zumbido de carga, bem baixinho, enquanto está na base
    luz = [(f / fps, v) for f, k, v in ev["eventos"] if k == "luz"]
    for i, (t0, v) in enumerate(luz):
        if v == "carga":
            t1 = luz[i + 1][0] if i + 1 < len(luz) else total
            n = int((t1 - t0) * SR)
            tt = np.arange(n) / SR
            hum = (0.6 * np.sin(2 * np.pi * 120 * tt) + 0.3 * np.sin(2 * np.pi * 240 * tt)) * (0.7 + 0.3 * np.sin(2 * np.pi * tt / 2.5))
            place(mix, hum.astype(np.float32), t0, db(-44))
    peak = float(np.max(np.abs(mix))) or 1.0
    mix = np.clip(mix / max(peak, 1.0) * 0.95, -1, 1)
    wav = BODY / "renders" / "sala" / f"som_{paleta}.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((mix * 32767).astype(np.int16).tobytes())
    print(f"som: {wav} ({total:.1f} s)")

    frames = BODY / "renders" / "sala" / f"quadros_{paleta}"
    if not any(frames.glob("q_*.png")):
        print("sem quadros renderizados ainda; só o som foi gerado")
        return
    out = BODY / "renders" / f"valentina_sala_{paleta}.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-start_number", "0",
                    "-i", str(frames / "q_%04d.png"), "-i", str(wav),
                    "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", str(out)], check=True)
    print(f"vídeo: {out}")


if __name__ == "__main__":
    main()
