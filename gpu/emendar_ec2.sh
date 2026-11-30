#!/usr/bin/env bash
# Emenda mais uma rodada na mesma EC2, depois que o preparar_ec2.sh terminou (e antes de ela
# desligar sozinha): baixa o código novo, começa dos pesos da rodada que acabou e treina de novo.
#
#   bash emendar_ec2.sh [minutos de treino] [limite em minutos]     (padrão 60 e 75)
#
# Copie gpu/saida para o Mac ANTES: a saída anterior vai para gpu/saida_anterior e a nova
# rodada escreve em gpu/saida. A máquina desliga sozinha no limite.
set -euo pipefail

MINUTOS="${1:-60}"
LIMITE="${2:-75}"

sudo shutdown -c || true
sudo shutdown -h "+${LIMITE}" "Rémige: limite de tempo da rodada emendada"

cd ~/remige
git pull --ff-only
rm -rf gpu/saida_anterior
mv gpu/saida gpu/saida_anterior
mkdir -p gpu/saida
.venv-gpu/bin/python gpu/adaptar_pesos.py gpu/saida_anterior/politica_gpu.npz 0
.venv-gpu/bin/python -u gpu/treinar_gpu.py --minutos "${MINUTOS}" --passos 800000000 --avaliacoes 201 2>&1 \
  | grep --line-buffered -v -i "warp\|deprecat" | tee gpu/saida/log.txt

echo "== pronto. Traga gpu/saida para o Mac. A máquina desliga em 10 min."
sudo shutdown -c || true
sudo shutdown -h +10 "Rémige: refino terminado"
