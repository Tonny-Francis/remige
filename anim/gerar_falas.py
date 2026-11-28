"""Gera as falas da animação com a voz da Valentina, localmente (OmniVoice em MLX).

    ../valentina/mac-tts/.venv/bin/python3 anim/gerar_falas.py

Usa o mesmo clone de voz do serviço mac-tts do repositório da Valentina
(mac-tts/voices.json, voz "ar"; caminho em VALENTINA_TTS, padrão ../valentina/mac-tts) e os
pesos já baixados (HF_HUB_OFFLINE=1). Grava anim/audio/<id>.wav (24 kHz) e
anim/audio/duracoes.json, que a animação usa para sincronizar.
"""

from __future__ import annotations

import json
import os
import sys
import time
import wave
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")

import numpy as np

HERE = Path(__file__).resolve().parent
TTS = Path(os.environ.get("VALENTINA_TTS", HERE.parents[1] / "valentina" / "mac-tts"))
OUT = HERE / "audio"
SR = 24000


def main() -> None:
    from mlx_audio.tts.models.omnivoice.utils import create_voice_clone_prompt
    from mlx_audio.tts.utils import load_model

    voices = json.loads((TTS / "voices.json").read_text())["voices"]
    voice = voices["ar"]
    falas = json.loads((HERE / "falas.json").read_text())["falas"]
    only = set(sys.argv[1:])
    OUT.mkdir(exist_ok=True)

    t0 = time.monotonic()
    model = load_model(os.environ.get("MAC_TTS_MODEL", "mlx-community/OmniVoice-bfloat16"))
    ref = create_voice_clone_prompt(str(TTS / voice["ref_audio"]), tokenizer=model.audio_tokenizer,
                                    max_duration_s=10.0)
    print(f"modelo carregado em {time.monotonic() - t0:.1f} s")

    dur_path = OUT / "duracoes.json"
    duracoes = json.loads(dur_path.read_text()) if dur_path.exists() else {}
    for fala in falas:
        if only and fala["id"] not in only:
            continue
        t = time.monotonic()
        parts = [np.array(r.audio, dtype=np.float32).squeeze()
                 for r in model.generate(text=fala["texto"], ref_tokens=ref, ref_text=voice["ref_text"],
                                         language="es", num_steps=int(os.environ.get("MAC_TTS_STEPS", "32")))]
        audio = np.concatenate(parts)
        peak = float(np.max(np.abs(audio))) or 1.0
        pcm = (np.clip(audio / peak * 0.9, -1, 1) * 32767).astype(np.int16)
        with wave.open(str(OUT / f"{fala['id']}.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(pcm.tobytes())
        duracoes[fala["id"]] = round(len(pcm) / SR, 3)
        print(f"{fala['id']}: {duracoes[fala['id']]:.2f} s de áudio em {time.monotonic() - t:.1f} s")
    dur_path.write_text(json.dumps(duracoes, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
