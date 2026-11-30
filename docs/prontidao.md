# Quando o Rémige está pronto para andar de verdade

Combinado em 29/11/2026: os portões são cumpridos **em ordem, sem pular**, e a construção
só começa depois do ok do treino. Os números são a proposta inicial; mudar um deles é uma
decisão registrada aqui, com o motivo.

**Estado atual: antes do portão 1.**

**Mudança de 29/11/2026, após a [revisão de engenharia](revisao-engenharia.md):** o portão 4
(servo medido) passa a vir **antes** de novos treinos na GPU, com exceção de compra aprovada
(2 STS3215 de 12 V e o adaptador USB). Decididos também: servos de 12 V com bateria 3S, andar
rodando no ESP32-S3, roll da cabeça mantido. Antes da próxima rodada, a simulação ganha o
modelo de servo real (curva torque × velocidade, tensão, calor) e os critérios por junta.
Feito no mesmo dia (`sim/servo.py`, `prova.py --servo 12v`): a política atual anda, mas o joelho
passa ~19% do tempo no limite do servo e esquentaria além do corte; parado, ela marcha. Detalhe
e próximos passos do treino em [revisao-engenharia.md](revisao-engenharia.md#resultado-do-d-s1-a-política-atual-com-o-servo-real-29112026).
O treino (Mac e MJX) já usa esse servo, com custo de calor e "parado de verdade"; falta a
rodada na GPU, que pela ordem nova espera a medição do servo. Parado em pé, o joelho já passa
do limite de calor estimado: candidato a mola no joelho ou a braço menor.

## Antes da prova

- [x] Contato entre as pernas na simulação (29/11): pés, canelas e coxas colidem entre si.
- [x] A prova (29/11): [sim/prova.py](../sim/prova.py), 300 tentativas de 20 s sem
      perturbação, 300 com todas e 60 por perturbação isolada. Roda em ~30 s no Mac.

```bash
uv run --no-project --with mujoco --with gymnasium --with stable-baselines3 python -I sim/prova.py gpu/pesos_iniciais.npz
```

Para virar número, a prova fixou três limites que estavam em palavras: parado, o robô
deriva no máximo 5 cm em 20 s e os pés saem do chão no máximo 0,2 vez por segundo; pé
apoiado escorrega no máximo 2 cm/s. A velocidade máxima das juntas é 4,7 rad/s (catálogo
do STS3215, a medir).

## Portão 1: prova na simulação

- [ ] Quedas em menos de 1% das tentativas
- [ ] Erro de velocidade de até 1,5 cm/s
- [ ] Inclinação do tronco: média abaixo de 5°, nunca acima de 15°
- [ ] Comando parado: fica no lugar, sem marchar
- [ ] Torque dos servos: média abaixo de 40% do máximo, picos abaixo de 80%
- [ ] Velocidade das juntas dentro do que o servo alcança
- [ ] Pés sem arrastar, e uma perna nunca atravessa a outra

## Portão 2: prova de estresse

A mesma prova, em condições piores que as do treino. Passa com pelo menos 95% das
tentativas sem cair.

- [ ] Chão mais liso e mais áspero
- [ ] Massa 20% diferente
- [ ] Servo 30% mais fraco
- [ ] Atraso nos comandos (20 a 40 ms) e folga nas juntas
- [ ] IMU com ruído e desvio
- [ ] Empurrões

## Portão 3: outro simulador

- [ ] A política treinada na física leve da GPU passa no portão 1 também na física mais
      precisa do Mac (passo de 2 ms, mais iterações). Se só funciona em uma, ela aprendeu
      um truque do simulador.

## Portão 4: servos medidos

É o passo que mais pesa para dar certo no mundo real. Pede um STS3215 na mão.

- [ ] Medir atraso, folga, torque e velocidade do servo de verdade
- [ ] Pôr as medidas no modelo e treinar de novo
- [ ] Repetir os portões 1 a 3

## Requisito do desenho: levantar-se

Pedido em 29/11/2026. Há um caminho de bruços e nenhum de costas; o estudo, a mudança
recomendada e os passos estão em [levantar.md](levantar.md). Como muda o desenho, precisa ser resolvido **antes** de
construir, junto com os portões.

- [x] Desenho em que as pernas dobram o bastante para levantar de bruços, conferido nas
      peças (29/11, v8.2)
- [ ] Levanta de bruços e de costas na simulação, com colisão do corpo inteiro

## Portão 5: robô de verdade, por etapas

- [ ] Pendurado no ar
- [ ] No chão, com um cordão de segurança
- [ ] Solto: anda 1 metro em 9 de 10 tentativas sem cair

## Observações das rodadas

- **29/11/2026, primeira rodada que treinou na GPU** (partindo de 91,3 milhões de passos
  do Mac): os 16 robôs da gravação andam buscando equilíbrio, balançando e quase tombando.
  Nas gravações não há empurrões, então o balanço vem do próprio andar. Suspeitas ainda
  não testadas:
  - o roll do quadril está limitado demais para passar o peso de um pé para o outro;
  - o passo mais lento deixa cada pé mais tempo no ar;
  - a punição por inclinar o tronco é fraca perto dos pontos por seguir a velocidade;
  - se a recompensa não resolver: largura dos pés e altura do centro de massa.
- **Resultado dessa rodada** (213 milhões de passos na GPU, 40 min; política em
  `gpu/saida/rodada3/politica_gpu.npz`, fora do git):
  - na medição do treino, com variações e empurrões: 17,4 s em pé de 20 na última medição;
  - na física precisa do Mac, **sem variações nem empurrões**, 5 tentativas por comando
    (não é a prova dos portões): nenhuma queda em 25 e parado ficou parado; a velocidade
    saiu abaixo do pedido: 3,8 de 5, 7,5 de 10, 10,6 de 15 e 5,9 de 8 cm/s com giro de
    0,25 para 0,4 rad/s pedidos.

- **29/11/2026, rodada 5: primeira com o servo real** (g6.xlarge com L4, porque não havia
  g6e; 176 milhões de passos em 61 min a ~64 mil/s; política em
  `gpu/saida/rodada5/saida/politica_gpu.npz`, fora do git). Prova com o servo 12 V, comparada
  com a política anterior no mesmo servo:

  | | Antes | Rodada 5 |
  |---|---|---|
  | Quedas (normal) | 0,7% | 2,3% |
  | Erro de velocidade | 1,6 cm/s | **1,0** (passa) |
  | Estresse: quedas | 98% | **67%** |
  | Só atraso de 20 a 40 ms | 65% | **3%** |
  | Só empurrões | 52% | 43% |
  | Joelho: torque eficaz / calor | 0,66 N·m / 2,9 W | 0,56 / 2,2 W |
  | Joelho no limite do servo | 19% | 6% |
  | Parado: pés saindo do chão | 2,3 por s | 2,3 por s (não mudou) |
  | Parado: deriva | 23 cm | 28 cm |
  | Inclinação média / máxima | 10° / 19° | 11° / 41° |

  Aprendeu a conviver com o atraso e com o servo real, mas **continua marchando parado** e
  inclinado ~11°, e o joelho ainda passa do calor estimado. Próximo: entender por que o
  "parado de verdade" não pegou (a recompensa do relógio de passada pode estar ganhando dele)
  e a inclinação, antes de outra rodada.

- **Testes de desenho (29/11/2026):** a inclinação de ~11° é do jeito de andar, não do centro
  de massa (parado o corpo fica a 3°); joelho mais perto da linha do peso (3,5 cm) tira 36%
  do torque do joelho sem treino novo. Detalhe em [revisao-engenharia.md](revisao-engenharia.md).

- **Ajustes para a rodada 6 (29/11/2026), ainda sem treino:**
  - parado, o relógio da passada some da observação (antes a política seguia o ritmo e
    marchava);
  - quadril com mais curso na ação: girar ±11,5° (era ±5,7°) e abrir ±14,3° (era ±8,6°), em
    `sim/acao.py`, que agora é a fonte única da escala da ação no Mac e na GPU;
  - `gpu/pesos_iniciais.npz` = rodada 5 convertida para a escala nova (`adaptar_pesos.py`
    converte a última camada; os pesos passam a guardar a escala com que foram treinados).

  Ponto de partida, na prova com o servo 12 V (`sim/provas/partida_rodada6.json`): parado
  **deixa de marchar** (0,16 pés levantados por segundo, passa), mas cai em 24% das
  tentativas paradas, porque a política nunca ficou de pé sem o relógio; no total 14% de
  quedas. Andando também piora um pouco, porque o limite antigo cortava ações que agora
  passam. É o treino que precisa ensinar as duas coisas: espera-se que piore no começo.

- **Pernas em "V invertido" (29/11/2026, visto pelo usuário na janela):** parado, a política
  abre o quadril ~8 a 9° de cada lado (pés a 14 a 15 cm, contra 8 cm da pose de referência),
  nas duas políticas, a da rodada 5 e a de partida da 6. Não é proibido pela física (o quadril
  abre até 20°) e quase não força o servo (0,03 a 0,10 N·m), mas como o tornozelo só dobra para
  a frente e para trás, **o pé inclina junto: 9° em média, 16° no p95, apoiado na borda**. No
  robô real isso é pouca área de apoio, escorregar no porcelanato e desgaste da borda da sola.
  Próximo ajuste do treino: punir pé inclinado de lado quando apoiado e afastamento dos pés
  acima de ~10 cm parado.

- **v8.3 aplicada (30/11/2026):** joelho a 4,5 cm, mola de 0,25 N·m no joelho e corpo mais
  leve (1,80 kg). Parado, o joelho cai para 0,25 N·m (~0,8 W, abaixo do limite estimado).
  A política da rodada 5 não serve mais (o corpo mudou e pesa ~30% mais): a próxima rodada
  de GPU treina neste corpo, com a mola, desde os pesos atuais.

- **Rodadas 6 e 7 (30/11/2026), corpo v8.3, servo 12 V** (g6.xlarge; a 7 emendada na mesma
  máquina, com pé plano, pés na largura do quadril parado e inclinação mais cara):

  | Portão 1 | Rodada 6 | Rodada 7 | Limite |
  |---|---|---|---|
  | Quedas | 1,3% | **0%** | até 1% |
  | Erro de velocidade | 0,4 | 0,6 cm/s | até 1,5 |
  | Inclinação média / máxima | 9,5° / 40° | 6,6° / 16° | 5° / 15° |
  | Parado: deriva / pés no ar | 4 cm / 0 | 1,8 cm / 0 | 5 / 0,2 |
  | Joelho: torque eficaz | 0,47 | 0,45 N·m | até 0,60 |
  | Calor da pior junta [E] | 80 °C | 77 °C (joelho dir., 1,7 W; esq. 1,3 W) | até 60 °C |
  | Pernas se tocando | 1,3% | 1,3% | 0% |
  | Estresse (tudo junto) | 62% | 60% | até 5% |
  | Só empurrões | 13% | 20% | — |

  Rodada 7 passa em 8 de 12. Rodada 8 (emendada): calor mais caro (0,10 por W e 1,5 por W
  acima de 1 W), simetria (0,5 por W de diferença entre as pernas), inclinação 20 e pés a
  pelo menos 7 cm.

- **Rodada 8 desandou na segunda metade.** Aos 27 min ela era a melhor até então (0% de
  quedas, joelho mais frio: 1,54/1,17 W, estresse 50%), mas depois dos ~45 min os episódios
  caíram de 19 para 11 s e, no fim, ela caía em 18% das provas. Causa: com as punições de
  calor e simetria mais caras, cada passo passou a valer negativo e cair cedo virou a melhor
  estratégia (a recompensa subia enquanto os episódios encurtavam). **Rodada 9** (emendada a
  partir da política dos 27 min da rodada 8): bônus por passo em pé de 0,5 para 2, queda de
  10 para 50, calor moderado (0,07 por W, 1,0 acima de 1 W) e simetria 0,3.

- **Rodada 9 (30/11/2026):** a correção funcionou (não desandou: episódios de ~18 s até o
  fim), mas o resultado empatou com a rodada 7. Cópias a cada 15 min, todas testadas:

  | | Passa | Quedas | Inclinação | Calor [E] | Joelho dir./esq. | Estresse | Só empurrões |
  |---|---|---|---|---|---|---|---|
  | Rodada 7 | 8/12 | 0% | 6,6° | 77 °C | 1,69/1,31 W | 60% | 20% |
  | Rodada 8, 27 min | 8/12 | 0% | 7,4° | 73 °C | 1,54/1,17 W | 50% | 27% |
  | Rodada 9, 20 min | 8/12 | 0% | 6,4° | 80 °C | 1,79/1,24 W | 62% | 20% |
  | Rodada 9, 35 min | 8/12 | 0% | 7,3° | 77 °C | 1,66/1,22 W | 52% | 30% |
  | **Rodada 9, 50 min** | 8/12 | 0% | 6,7° | 75 °C | 1,60/1,31 W | 53% | **15%** |
  | Rodada 9, final | 8/12 | 0% | 7,1° | 74 °C | 1,56/1,22 W | 53% | 33% |

  Escolhida a dos **50 min** (melhor contra empurrões, calor e inclinação no meio): virou o
  `gpu/pesos_iniciais.npz`. Conclusões: ajustar pesos da recompensa já rende pouco; a perna
  direita continua mais carregada (a punição de simetria não basta: o próximo passo é treinar
  com a situação espelhada); as "pernas se tocando" dão sempre 1,3% (as mesmas 4 tentativas
  em todas as políticas: vale olhar se é a prova); o calor só se resolve de vez com a medição
  do servo.

- **Preparação da rodada 10 (30/11/2026), sem GPU:**
  - **"Pernas se tocando" era da prova, não da política.** As 4 tentativas (sempre as
    mesmas) tocavam em t = 0,02 s: o sorteio da pose inicial às vezes começava com os pés
    sobrepostos (3 a 8 mm). A variação da pose inicial agora é limitada a ±0,04 rad (Mac e
    MJX). Com isso, a rodada 9 aos 50 min passa em **9 de 12** (pernas se tocando: 0%).
  - **O treino passa a ver o que a prova de estresse cobra** (`sim/acao.py → VARIACAO`):
    servo até 30% mais fraco (era 15%), massa de **cada corpo** ±20% (era só o tronco ±15%),
    atrito ×0,3 a 1,5, IMU com erro fixo por episódio e ruído 0,04 (era só ruído 0,02) e 1° de
    erro na leitura das juntas. Antes, cada perturbação sozinha derrubava pouco, mas todas
    juntas derrubavam 53%: a prova cobrava coisas que o treino nunca tinha visto.

### Fichas dos servos conferidas (29/11/2026): três alertas

- **Tensão:** o STS3215 de 7,4 V trabalha de 4 a 7,4 V e se protege fora disso
  ([ficha](https://core-electronics.com.au/attachments/uploads/sts3215-smart-servo-datasheet-translated.pdf),
  limite ajustável). A bateria 2S cheia dá 8,4 V.
- **Torque nominal:** 0,49 N·m (trava 1,91). Na simulação, andando a 10 cm/s, o joelho usa
  0,55 a 0,57 N·m eficazes (0,58 a 0,60 parado, marchando). O limite do portão 1 (média até
  40% da trava, 0,76 N·m) está acima do nominal.
- **Velocidade:** 52 RPM sem carga = 5,4 rad/s (a prova usa 4,7, valor da versão de 12 V). A
  simulação **não limita** a velocidade, e joelho e tornozelo chegam a ~6 rad/s.

Nenhum limite foi mudado; decidir com a revisão do engenheiro.

### Prova da rodada 1 (29/11/2026)

| Portão 1 | Medido | Limite | |
|---|---|---|---|
| Quedas | 0,7% | até 1% | passa |
| Erro de velocidade | 2,0 cm/s | até 1,5 | falha |
| Inclinação média | 10,0° | até 5° | falha |
| Inclinação máxima (99%) | 17,5° | até 15° | falha |
| Parado: deriva | 4,6 cm | até 5 | passa |
| Parado: pés saindo do chão | 2,3 por s (marcha) | até 0,2 | falha |
| Torque médio / pico | 13% / 51% | até 40% / 80% | passa |
| Velocidade das juntas | 5,8 rad/s | até 4,7 | falha |
| Pés arrastando | 1,2 cm/s | até 2 | passa |
| Pernas se tocando | 1,3% das tentativas | 0% | falha |

Portão 2: **98,7% de quedas**. Uma perturbação de cada vez: **atraso de 20 a 40 ms, 100%**;
empurrões, 35%; IMU com ruído, 2%; atrito, massa, força dos servos e leitura das juntas, 0%.
Na física leve da GPU os números são praticamente os mesmos (portão 3 promissor).

### O que mudou para a rodada 2

- **Atraso no comando** de 0 a 40 ms, sorteado a cada episódio; a rede passa a ver as duas
  últimas ações (observação de 41 para 51, entradas novas com peso zero).
- **Inclinação** do tronco custa bem mais (`8 × seno²`).
- **Parado:** pé fora do chão e junta em movimento custam pontos; 20% dos comandos são parado.
- **Velocidade:** a recompensa usa a velocidade suavizada em meia passada e é mais exigente.
- **Juntas** acima de 4 rad/s perdem pontos; pés a menos de 6,5 cm um do outro também.
- Testado e **descartado**: ampliar os limites do quadril. O comando bate no limite em até
  54% do tempo, mas ampliar fazia a política começar pior (erro de 4,3 contra 2,0 cm/s). Fica
  para decidir depois da rodada 2.

