"""Embute as imagens (JPEG leves) no template e gera ficha/ficha.html.

    python3 ficha/montar_ficha.py <pasta com os .jpg>
"""
import base64
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
imgs = Path(sys.argv[1])
html = (HERE / "ficha.template.html").read_text()


def data_uri(m: re.Match) -> str:
    f = imgs / f"{m.group(1)}.jpg"
    return "data:image/jpeg;base64," + base64.b64encode(f.read_bytes()).decode()


out = re.sub(r"\{\{img:([a-z0-9_]+)\}\}", data_uri, html)
(HERE / "ficha.html").write_text(out)
print(f"ficha.html: {len(out) / 1e6:.1f} MB")
