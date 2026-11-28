#!/usr/bin/env bash
# Demonstração do rosto sem a Valentina: percorre estados e humores e simula a fala.
# Uso: ./demo.sh [host]   (padrão localhost). Ctrl+C para parar.
set -euo pipefail
HOST="${1:-localhost}"
T="${FACE_TOPIC:-valentina/face}"
state() { mosquitto_pub -h "$HOST" -t "$T/state" -r -q 1 -m "{\"state\":\"$1\"}"; }
mood() { mosquitto_pub -h "$HOST" -t "$T/mood" -r -q 1 -m "{\"mood\":\"$1\",\"intensity\":${2:-1}}"; }
level() { mosquitto_pub -h "$HOST" -t "$T/level" -m "$1"; }

speak() {  # ~4 s de "fala": sílabas de volume variado a ~12 Hz
  state speaking
  for v in 40 180 220 90 0 150 240 200 60 0 0 120 210 170 30 0 200 255 160 80 0 \
           0 140 230 190 70 0 110 200 120 0 0 170 250 210 90 30 0 0 0 130 220 150 40 0; do
    level "$v"; sleep 0.08
  done
}

trap 'mood neutral; state idle; exit 0' INT TERM

while true; do
  # uma conversa
  mood neutral;    state idle;      sleep 3
  state awake;     sleep 0.8
  state listening; sleep 2.5
  state thinking;  sleep 2
  mood happy;      speak
  state listening; sleep 2

  # os humores, um de cada vez, em repouso
  state idle
  for m in happy sad surprised angry curious proud worried sleepy; do
    mood "$m"; sleep 2.5
  done

  # falando preocupada, depois o erro
  mood worried 0.7; speak
  mood neutral;     state error; sleep 1.5
done
