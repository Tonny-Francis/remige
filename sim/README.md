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

## Teste de treino no Mac: equilíbrio

Antes de pagar GPU, a cadeia de treino é testada no Mac com uma tarefa curta: ficar em
pé e aguentar empurrões. Ela usa o mesmo modelo e o que o robô de verdade lê: IMU
(gravidade e giroscópio) e posição e velocidade dos servos.

```bash
D=(--no-project --with mujoco --with gymnasium --with stable-baselines3 --with "imageio[ffmpeg]")
uv run "${D[@]}" python -I sim/treino/treinar.py base              # sem aprender
uv run "${D[@]}" python -I sim/treino/treinar.py treinar 3000000   # PPO, 8 robôs em paralelo
uv run "${D[@]}" python -I sim/treino/treinar.py avaliar           # compara com a base
uv run "${D[@]}" python -I sim/treino/treinar.py video             # renders/sim_equilibrio.mp4
```

- **Ação:** quanto cada um dos 10 servos das pernas sai da pose de pé, a 50 Hz. A perna
  trabalha para a frente e para trás (pitch, joelho e tornozelo, até ±0,25 rad); abrir
  para o lado e girar ficam pequenos (±0,10 e ±0,05 rad) e custam na recompensa.
- **Empurrão:** a cada 1 a 3 s, uma força horizontal no tronco por 0,1 s.
- **Recompensa:** ficar em pé e na altura certa, com pouco tranco e pouco esforço dos
  servos. Cair custa caro e encerra o episódio.

Resultado (15 min de treino, 6 milhões de passos, avaliado sem ruído em 30 episódios):

| Empurrão | Sem aprender | Depois do treino |
|---|---|---|
| 3–7 N | caiu 25 de 30 (6,3 s em pé, de 10) | caiu 16 de 30 (8,1 s) |
| 7–12 N | caiu 30 de 30 (2,5 s) | caiu 30 de 30 (3,4 s) |

A cadeia funciona: ele aprende a segurar empurrões leves. Para os fortes, ele precisaria
dar um passo, e isso fica com o treino do andar.

Para ver os robôs aprendendo, numa janela 3D com 8 cópias no mesmo chão (todas com a
política mais recente, cada uma com os seus empurrões):

```bash
uv run --no-project --with mujoco --with gymnasium --with stable-baselines3 mjpython -I sim/treino/varios.py 8
```

Duas lições do primeiro treino, já incorporadas:

- Com o roll e o yaw livres, ele abria as pernas para os lados. A perna de ave trabalha
  para a frente e para trás; abrir e girar ficaram pequenos e custam na recompensa.
- O comando ia direto para o servo, e a política aprendeu a tremer e arrastar os pés.
  Agora o alvo passa por um filtro, como num servo de verdade (~45 ms), e pé apoiado
  que escorrega custa caro.

## Quedas

O que bate, com que força e o que os servos aguentam: [docs/quedas.md](../docs/quedas.md)
(`quedas.py`).

## Andar no Mac (a GPU só refina)

> Desde 29/11/2026 a observação tem 51 números (as duas últimas ações) e o comando chega
> com atraso. O treino antigo do Mac (pasta `andar`, 41) fica guardado; um treino novo no
> Mac começa em `andar_v2`. A prova de qualquer política é o `sim/prova.py`.

O treino do andar roda no Mac por dias. Quando houver GPU, ela refina a partir daqui, em
vez de começar do zero.

```bash
D=(--no-project --with mujoco --with gymnasium --with stable-baselines3)
caffeinate -i uv run "${D[@]}" python -I sim/treino/andar_treinar.py treinar   # começa ou continua
uv run "${D[@]}" mjpython -I sim/treino/andar_treinar.py ver                   # janela 3D ao vivo
uv run "${D[@]}" python -I sim/treino/andar_treinar.py avaliar                 # segue o comando?
```

- **Comando:** velocidade para a frente de 0 a 15 cm/s e giro. 15% das vezes o comando é
  zero, e ele marca passo no lugar.
- **Relógio de passada:** um ciclo de 0,9 s diz quando cada pé deve estar no ar.
  Levantar o pé na hora certa ganha pontos; arrastar perde. Com comando zero, os dois
  pés ficam no chão. A primeira versão (ciclo de 0,6 s, sem custo para o tronco que
  sacode) saiu um trote.
- **Variação:** atrito do chão (0,6 a 1,3), massa do tronco (±15%), força dos servos
  (±15%), ruído na IMU e empurrões leves.
- **Dias de treino:** salva a cada ~1 milhão de passos e continua de onde parou. Ctrl+C
  salva antes de sair. O progresso fica em `sim/treino/andar/progresso.csv`.
- **Para a GPU:** além do arquivo do treino, salva `politica_pesos.npz`, só a rede
  (256 × 256, ELU) num formato neutro. O treino na GPU, com o mesmo ambiente, começa
  desses pesos e usa as horas pagas para variar muito mais.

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
