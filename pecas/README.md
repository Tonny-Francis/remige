# Peças para imprimir

Geradas por `blender/pecas.py` a partir do `params.json`. As medidas estão em mm.
Não edite os STL: mude o `params.json` ou o script e gere de novo.

```bash
blender -b -P blender/pecas.py              # gera os STL e o relatorio.json
blender -b -P blender/pecas.py -- --render  # também renderiza a cabeça montada
```

![Cabeça e pescoço montados na base de bancada](../renders/pecas_cabeca_3q.png)

## Primeiro protótipo: cabeça e pescoço

| Arquivo | Qtd | Como imprimir |
|---|---|---|
| `cabeca/cabeca_frente.stl` | 1 | frente do visor na mesa; suporte só nos furos dos olhos |
| `cabeca/cabeca_traseira.stl` | 1 | abertura para cima |
| `cabeca/antena.stl` | 2 | em pé, base na mesa |
| `pescoco/pescoco.stl` | 1 | deitado, com o garfo na mesa |
| `pescoco/suporte_roll.stl` | 1 | com o piso na mesa |
| `pescoco/prato_yaw.stl` | 1 | com o prato de cima na mesa |
| `bancada/base_bancada.stl` | 1 | base na mesa |

## Quadril (para depois, com as pernas)

| Arquivo | Qtd | O que faz |
|---|---|---|
| `quadril/quadril_A_dir.stl`, `quadril_A_esq.stl` | 1 de cada | aparafusa no disco do yaw (pelo cubo que gira no rolamento do chassi) e segura o servo de roll deitado |
| `quadril/quadril_B_dir.stl`, `quadril_B_esq.stl` | 1 de cada | aparafusa no disco do roll e abraça o servo de pitch |

## Tronco: estrutura (v8.3)

| Arquivo | Qtd | O que faz |
|---|---|---|
| `tronco/chassi.stl` | 1 | Prende os dois servos de yaw do quadril e o servo da base do pescoço. Em cada lado, um rolamento **6804-2RS** (20 × 32 × 7 mm) entra por baixo; o cubo do suporte A passa por ele e aparafusa no disco do servo. Assim o servo só gira a perna: o peso e as pancadas vão para o rolamento e para a estrutura. Imprimir com as sapatas na mesa. |

O servo de yaw aparafusa pelos dois furos da ponta longe do eixo (os perto do eixo caem no
vão do rolamento) e fica encaixado no berço. Os furos de fixação na carcaça ficam para a v2,
com as peças na mão.

Ordem para gerar tudo: `blender/pecas.py` (STL) → `blender/build_droid.py` (render, que
importa estes STL) → `blender/exportar_malhas.py` e `sim/gerar_mjcf.py` (simulação).

## Pé (v8.3)

| Arquivo | Qtd | O que faz |
|---|---|---|
| `pe/pe_dir.stl`, `pe/pe_esq.stl` | 1 de cada | Sola plana com o contorno do pé (58 × 85 mm, 6 mm) e uma bota que abraça a ponta de baixo do servo do tornozelo, por baixo, pela frente, por trás e por dentro. A face do disco fica livre para a placa da canela. Imprimir com a sola na mesa; sola de TPU de 2 a 3 mm colada por baixo. |

Conferido: o tornozelo gira de −60° a +60° sem a bota bater nas placas da canela, no servo do
joelho nem no disco. Como fixar o servo na bota (parafusos no fundo da caixa ou abraçadeira)
fica para conferir com o servo na mão. Cada pé tem ~41 cm³ de plástico (o modelo da
simulação ainda supõe 30 g por pé; atualizar quando pesar).

## Material e configuração

PETG, camada de 0,2 mm, 3 perímetros, 25% de preenchimento giroide. Os suportes e o
pescoço levam carga dos servos: use 4 perímetros neles. Tudo junto gasta ~350 g de
filamento.

## Montagem

- **Parafusos:** M2 × 6 nos discos dos servos (4 por disco no STS3215, 2 no SCS0009).
- **Pinos:** M3 × 10, com porca, nos eixos traseiros (idler) dos servos de pescoço e de acenar.
- **Telas:** entram por trás no bolso de cada olho. Prenda com uma gota de cola quente.
- **Frente e traseira da cabeça:** encaixam pelo rebaixo. Na v0, cola; na v1, ímãs.

## Folgas conferidas

O `relatorio.json` mostra, para cada peça, se a malha fecha, as medidas e o volume. Na
chave `_folgas`, ele diz até onde cada junta gira sem as peças baterem:

| Junta | Livre | Pedido |
|---|---|---|
| Pescoço (servo da base) | 49° para trás, 90° para a frente | ±35° |
| Acenar | 90° para cada lado | ±40° |
| Roll do quadril | 30° para dentro, 23° para fora | 10° para dentro, 20° para fora |

O `blender/fit_check.py` confere o resto: peças dentro da carcaça, o quadril girando
contra a eletrônica do tronco e a base de carga entre as pernas.

## Conferir com as peças na mão

Antes de imprimir tudo, imprima só o `prato_yaw` (rápido) e confira:

1. os furos do disco do STS3215 (4 × Ø2,2 em raio de 8 mm) e do SCS0009 (2 × Ø1,6 em raio de 4,5 mm);
2. a folga do berço do servo (0,3 mm por lado);
3. o diâmetro do pino traseiro do STS3215 (Ø3).

Se algo não bater, ajuste `HORN_STS`, `HORN_SCS` ou `FIT` no topo do `blender/pecas.py` e gere de novo.
