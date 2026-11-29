# Levantar-se sozinho

Requisito pedido em 29/11/2026: depois de cair, o Rémige precisa voltar a ficar em pé.

**Estado (29/11/2026): há um caminho de bruços, não há de costas.** A pelve baixa (tronco 2 cm
mais alto em relação ao quadril) foi **aplicada** no `params.json` (v8.2). As tabelas abaixo
são do estudo, em relação ao corpo de antes (v8.1), que ficou como "atual" nelas.

## Estudo de tamanho e formato

```bash
blender -b -P blender/variantes.py
uv run --no-project --with mujoco --with numpy python -I sim/estudo_corpo.py
```

Busca, no plano de lado, um caminho de poses paradas e equilibradas de deitado até em pé,
com as peças do desenho colidindo entre si. O torque é o estático, com a força no pescoço
quando a cabeça apoia. Os caminhos de `atual`, `quadril_aberto`, `pelve_baixa`,
`pelve_baixa_20` e `menor_80_aberto` foram conferidos peça a peça no Blender: nenhuma batida.

![atual, pelve baixa 2 cm, quadril aberto e 80% com quadril aberto](../renders/estudo_corpo.jpg)

| Variante | Altura | Massa | Quadril (graus) | De bruços (torque, % do servo) | Começa deitado | Lateral* | Peças cabem |
|---|---|---|---|---|---|---|---|
| atual | 422 mm | 1,39 kg | −48 / 46 | 36% | não (tronco a 75°) | 29% | sim |
| **pelve baixa 2 cm** | **442 mm** | 1,39 kg | −66 / 128 | **18%** | **sim** | **29%** | **sim** |
| pelve baixa 3 cm | 452 mm | 1,39 kg | −74 / 130 | 20% | sim | 29% | sim |
| quadril aberto (7,8 cm) | 422 mm | 1,39 kg | −62 / 126 | 15% | não (80°) | 56% | sim |
| pernas 25% maiores | 462 mm | 1,42 kg | −64 / 46 | 38% | não | 29% | sim |
| 80% do tamanho | 350 mm | 1,26 kg | −18 / 44 | 33% | não | ~21% | computador e bateria não |
| 80% com quadril aberto | 350 mm | 1,26 kg | −30 / 94 | 15% | não (75°) | ~42% | computador e bateria não |
| 80% com cabeça menor | 343 mm | 1,26 kg | −30 / 94 | 17% | não | ~42% | 12 peças não |

Nenhuma variante levanta **de costas**.

\* Lateral: estimativa simples do torque no servo que abre o quadril com o robô num pé só
(peso × distância do quadril ao meio), em % do servo. É o que mais piora ao abrir o quadril.

**Diminuir o tamanho compensa?** Pouco, e não sozinho. A 80%, o torque parado em pé cai de
0,40 para 0,31 N·m (−23%) e a massa 9%, mas o caminho de levantar continua pesado (33%)
porque o problema é de formato; o computador e a bateria deixam de caber, e a cabeça não
encolhe. Os torques do andar já são baixos (média 12%, pico 51%).

Limites do estudo: sem dinâmica nem impulso; as duas pernas iguais; pés já no chão no
começo (levar os pés até lá deitado não foi conferido); de lado não foi estudado; o torque
ignora o peso das próprias pernas; a cabeça apoia no chão e precisa de proteção. Subir o
tronco eleva o centro de massa em até 2 cm, e o efeito disso no andar não foi testado.

## Depois de aplicar (v8.2)

- Curso medido: quadril −66° a 128°, joelho até 80° de um lado e 150° do outro.
- Caminho de bruços começando deitado reto, 18% do torque do servo, conferido peça a peça.
- `fit_check.py`: tudo cabe, sem colisões, quadril com 3,2 mm de folga no movimento; a base
  de carga subiu 2 cm junto.
- Andar: a política da rodada 1 anda no corpo novo quase igual (0,7% de quedas na prova,
  erro de velocidade 1,8 cm/s), em [sim/provas](../sim/provas).
- A simulação passou a usar os cursos do desenho.

## O que a mecânica da v8.1 permitia

Medido por [blender/curso_juntas.py](../blender/curso_juntas.py) nas peças do desenho, uma
junta de cada vez, com as outras na pose de referência. Sem fios, parafusos nem suportes
impressos, então o curso real tende a ser menor. Detalhe em `fit/curso_juntas.json`.

| Junta | Livre no desenho | O que bate | Na simulação | Microduck |
|---|---|---|---|---|
| Quadril, frente/trás | +46° / −48° | coxa na barriga; servo do joelho no tronco | ±60° (**mais que o desenho**) | ±90° |
| Joelho | +74° / −150° | pé no tronco | −30° a 120° (**mais que o desenho**) | ±90° |
| Tornozelo | +140° / −98° | pé na canela | ±50° | ±90° |
| Quadril, abrir | 8° dentro / 22° fora | pé no outro tornozelo; discos | 10° / 20° | ±22° |
| Quadril, girar | 24° / 40° | coxa na barriga; os pés | ±25° | −25° a 30° |
| Pescoço | +52° / −116° | servo no tronco | ±35° | −90° a 60° |
| Cabeça, acenar | +104° / −34° | cabeça no próprio servo | ±40° (**mais que o desenho**) | ±90° |

O joelho depende do quadril: o limite acima é com o quadril parado.

As ações do andar ficam dentro desses cursos (quadril ±29°, joelho ±34°), então a rodada 2
não depende disto.

## Os dois primeiros testes

O primeiro, com formas simplificadas, apontou poses agachadas em que os pés atravessam o
tronco (ele só olhava os cantos dos pés). O segundo concluiu, a partir dessas poses, que a
estrutura não permitia levantar, o que também foi longe demais: a busca completa acima
acha um caminho de bruços no desenho atual, mas começando apoiado na cabeça com os pés já
embaixo, e não deitado reto.

## Como o Microduck faz

Fonte: [pollen-robotics/microduck_rl](https://github.com/pollen-robotics/microduck_rl),
código em Apache 2.0; as malhas 3D são CC BY-NC-SA 4.0 e **não** são usadas aqui.

- **Corpo:** ~800 g e 25 cm, juntas das pernas com ±90°, pescoço e cabeça com curso grande.
  Servos XL330 (0,96 N·m na simulação deles). Torque dividido por peso × altura: ~4,8 deles
  contra ~3,3 nosso (STS3215, 1,9 N·m, 1,39 kg, 0,42 m): temos cerca de 2/3 da folga.
- **Um comportamento treinado** por PPO no MuJoCo. Há uma política só para levantar e outra
  que anda e se recupera, ensinada por imitação das duas primeiras.
- **Começos de episódio em currículo:** primeiro em pé e sentado, depois de bruços, e de
  costas por último.
- **Recompensa pelo destino** (altura, tronco reto, pose), sem trajetória desenhada à mão.
- **Suavidade só depois de aprender:** a punição por ação brusca começa fraca e cresce; ligar
  cedo faz "não fazer nada" vencer.
- **Colisão do corpo inteiro** com o chão e consigo mesmo.
- **Variação:** centro de massa, massa, atrito das juntas, IMU torta em até 6° (2° era
  pouco), desvio nos sensores das juntas, tensão da bateria, atraso nos comandos, empurrões.
- Orçamento deles: 4.000 a 6.000 iterações com 4.096 robôs para recuperação.

## O que fazer, em ordem

1. ~~Aplicar a pelve baixa de 2 cm~~ (feito).
1. Procurar um caminho de costas (rolar de lado, pescoço como alavanca) e conferir como os
   pés chegam à posição inicial.
3. Pôr na simulação os cursos reais e a colisão do corpo inteiro.
4. Treinar levantar como política separada, depois que o andar passar nos portões.
5. Proteger cabeça, câmera e antenas.
