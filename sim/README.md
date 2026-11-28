# Simulação

Modelo do MuJoCo gerado do `params.json`: mesmas juntas, mesmos eixos e as massas das
peças reais. É a base para treinar o andar.

```bash
uv run --no-project --with mujoco python -I sim/gerar_mjcf.py              # gera sim/remige.xml
uv run --no-project --with mujoco --with pillow python -I sim/testar.py --render
```

![Em pé e agachada na altura da base](../renders/sim_em_pe.png)

## O que o teste confere

`testar.py` segura a pose de pé por 3 s e depois agacha até a barriga ficar na altura do
topo da base, com os pés parados. Ele mede o torque médio de cada servo e compara com o
máximo do STS3215 (1,9 N·m a 7,4 V, de catálogo). O resultado fica em `relatorio.json`.

Resultado atual: 1,39 kg. Em pé, o joelho é o que mais trabalha, com 0,41 N·m (22% do
máximo); agachada, com 0,55 N·m (29%). Os servos dão conta de ficar parada com folga.
Andar pede picos bem maiores que isso, e é o treino que vai dizer se sobra torque.

## Forma simplificada

A física usa caixas e cápsulas: o tronco é uma caixa, as pernas são cápsulas com os
servos como caixas nas juntas, e a cabeça é uma caixa. Só os pés (e o tronco, se cair)
tocam o chão. As massas vêm da lista de peças: tronco ~0,49 kg, cabeça ~0,17 kg,
5 servos por perna.

## Treinar o andar

O andar sai de aprendizado por reforço: milhares de cópias do robô treinando ao mesmo
tempo, com variação de massa, atrito, folga dos servos e empurrões, até a política andar
sem cair. Depois ela roda no robô a ~50 Hz, lendo a IMU e as posições dos servos.

Isso precisa de **GPU NVIDIA**. O MuJoCo Playground (MJX, em JAX) e o Isaac Lab são
feitos para CUDA. No Mac o MuJoCo roda bem para testar o modelo e ver a política andando,
mas o treino levaria dias em vez de horas.

Caminho:

1. **Modelo dos servos.** Medir o STS3215 de verdade (atraso, folga, torque pela
   velocidade) e pôr isso no simulador. É o que mais pesa para a política funcionar no
   robô real.
2. **Ambiente de treino.** Recompensa por seguir uma velocidade pedida, ficar em pé, pés
   sem escorregar e movimento suave. É o mesmo formato dos bípedes de servo abertos
   (Open Duck Mini), adaptado às medidas daqui.
3. **Treino na GPU.** Uma RTX 4090 ou similar por algumas horas. Pode ser alugada por
   hora (~US$ 0,40–0,70/h) ou uma placa própria.
4. **Teste no Mac** com a política exportada (ONNX), e depois no robô, primeiro
   pendurado e depois no chão.
