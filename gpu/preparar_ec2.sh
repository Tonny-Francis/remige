#!/usr/bin/env bash
# Prepara uma EC2 com GPU NVIDIA e roda o refino do andar. Depois desliga a máquina sozinha.
#
#   bash preparar_ec2.sh [minutos de treino] [limite em minutos]     (padrão 60 e 80)
#
# Feito para a AMI "Deep Learning Base OSS Nvidia Driver GPU AMI (Ubuntu 24.04)" (já vem com
# o driver da NVIDIA). O desligamento é "shutdown", que na EC2 para a instância (stop) se o
# comportamento de desligamento estiver no padrão: a hora da GPU para de contar, o disco fica.
set -euo pipefail

MINUTOS="${1:-60}"
LIMITE="${2:-80}"

echo "== rede de segurança: a máquina desliga em ${LIMITE} min, aconteça o que acontecer"
sudo shutdown -h "+${LIMITE}" "Rémige: limite de tempo"

echo "== GPU"
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv

if ! command -v uv >/dev/null; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
fi
export PATH="$HOME/.local/bin:$PATH"

if [ ! -d remige ]; then
  git clone --depth 1 https://github.com/Tonny-Francis/remige.git
fi
cd remige
git pull --ff-only

echo "== dependências (as mesmas versões testadas no Mac)"
uv venv --python 3.12 .venv-gpu
uv pip install --python .venv-gpu "jax[cuda12]==0.8.2" mujoco==4.0.1 mujoco-mjx==4.0.1 brax==0.14.2
.venv-gpu/bin/python -c "import jax; d = jax.devices(); print('JAX vê:', d); assert d[0].platform == 'gpu', 'sem GPU'"

echo "== refino por ${MINUTOS} min"
mkdir -p gpu/saida
.venv-gpu/bin/python -u gpu/treinar_gpu.py --minutos "${MINUTOS}" --passos 800000000 --avaliacoes 201 2>&1 | grep --line-buffered -v -i "warp\|deprecat" | tee gpu/saida/log.txt

echo "== pronto. Traga gpu/saida para o Mac. A máquina desliga em 10 min."
sudo shutdown -c || true
sudo shutdown -h +10 "Rémige: refino terminado"
