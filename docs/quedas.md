# Quedas: o que pode quebrar

Pergunta feita em 29/11/2026, antes da rodada 2.

**Resposta curta: sim.** No desenho v8.2, sem proteção, uma queda de pé pode quebrar as lentes
e telas, forçar as engrenagens do pescoço, da cabeça e do quadril e arrancar o microservo da
inclinação da cabeça. O treino no computador não arrisca nada; isto vale para o robô montado.

```bash
uv run --no-project --with mujoco --with numpy python -I sim/quedas.py   # grava sim/quedas.json
```

De pé, um empurrão para 8 lados com 3 forças; o corpo inteiro (formato das peças do render)
toca o chão. Contato "duro" cede ~3 mm; "para-choque" cede ~8 mm no corpo todo.

## O que bate primeiro (contato duro, servos firmes)

| Queda | Primeiro toque | Velocidade | Pico de força |
|---|---|---|---|
| Frente | lentes dos olhos (4 mm à frente do visor) | 2,5 m/s | ~940 N |
| Diagonal da frente | lentes, aro dos olhos e visor | 2,2–2,4 m/s | ~670 N |
| Lado | servo de abrir o quadril, que fica à vista | 1,4 m/s | ~840 N |
| Trás | canelas, depois o tronco (bateria e placas), depois a nuca e as antenas | 0,7 m/s | tronco ~530–660 N, cabeça ~420 N |

Do momento em que a inclinação passa de 25° até a batida há **0,16 a 0,28 s**.

## Engrenagens (torque que passa pela redução na batida)

Trava do STS3215: 1,9 N·m. Do microservo SCS0009: 0,22 N·m. Faixa entre as duas inércias
supostas para o motor; mediana das 24 quedas com servos firmes.

| Junta | Contato duro | Para-choque (inércia alta) |
|---|---|---|
| Pescoço | 5,3 a 8,4 N·m (3 a 4×) | 3,1 N·m (1,6×) |
| Acenar | 4,0 a 7,4 N·m (2 a 4×) | 2,3 N·m (1,2×) |
| Abrir o quadril | 4,0 a 6,4 N·m (2 a 3×) | 2,6 N·m (1,3×) |
| Inclinar a cabeça (micro) | 0,9 a 2,9 N·m (4 a 13×) | 1,1 N·m (5×) |

Nas piores quedas (p90) os valores chegam a até 3 vezes esses. Não há dado publicado de quanto
essas engrenagens aguentam em pancada (a ficha diz cobre no STS3215 e metal no SCS0009).

## O que ajuda

- **Amortecer** (8 mm que cedem): força na cabeça cai de ~380 para ~140 N na mediana e o torque
  nas engrenagens cai cerca de 60%.
- **Encolher ao perceber a queda** (pescoço e pernas, pose por lado, a 4,7 rad/s): protege a
  cabeça (para trás ela deixa de tocar; de lado ~310 → ~120 N; de frente ~800 → ~90 N), mas o
  pescoço continua levando o tranco, de frente até mais, e o **tronco** (bateria e placas) passa
  a levar mais: de costas, ~520 → ~1.040 N. Vale para a casca da cabeça, não para a engrenagem.
- **Soltar os servos** não ajuda: o que pesa é a inércia do motor atrás da redução.

## O que fazer antes de montar

1. Rosto: telas e lentes recuadas dentro de um aro macio (TPU) que toque primeiro.
2. Para-choques de TPU no servo do quadril, nas costas e na nuca; antenas flexíveis.
3. Inclinação da cabeça: tirar o microservo (cabeça fixa nesse eixo) ou pôr um que aguente.
4. Pescoço e acenar: acoplamento que cede ("salva-servo") ou peça fusível barata de trocar.
5. Bateria presa num suporte fechado; nada solto dentro.
6. Primeiros testes: cabo de segurança por cima e cabeça de mentira (mesmo peso, sem telas).

## Limites do estudo

Forças e torques são ordem de grandeza: peças não quebram nem dobram na simulação, a dureza do
contato e a inércia do motor foram supostas (o treino usa 0,005; medir no portão 4), os pés
são as caixas do treino, a queda parte de parado em pé e o "encolher" sabe o lado da queda e
usa o servo sem carga, o que é otimista. Fios, parafusos e a resistência das peças impressas
não foram avaliados.
