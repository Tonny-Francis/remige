# Rémige

Rémige é um pato-droid bípede de ~42 cm, feito do zero: pernas de ave com o joelho
dobrando para trás, tronco facetado, pescoço em S e uma cabeça com dois olhos de tela
redonda e antenas que mexem como orelhas. O visual é de droid, na linha dos robôs
expressivos de parque e de cinema, sem copiar nenhum.

Ele é o corpo da Valentina, uma assistente pessoal. A conversa e a memória rodam
num servidor em casa, e o robô cuida do corpo: andar, olhar, se expressar e voltar
sozinho para a base de carga.

![Frente, três quartos e lado](renders/tres_quartos.png)

## O que tem aqui

```
params.json            todas as medidas, em metros: a fonte única do corpo
blender/build_droid.py monta o droid no Blender a partir do params.json
blender/fit_check.py   confere se as peças reais cabem, se colidem e se a base passa
blender/animate_droid.py  animações de conferência (movimentos, caminhada)
anim/                  animação de prova de conceito numa sala realista, com voz
ficha/                 ficha técnica em HTML (medidas, componentes, ligações)
pecas/                 STL para imprimir: cabeça, pescoço, base de bancada, quadril
pcb/v0/                placa base de desenvolvimento: pinagem, conectores, energia
orcamento/             peças, preços e impostos; calcular.py soma tudo em reais
firmware/face/         firmware dos olhos (ESP32-S3 + GC9A01) e simulador no Mac
docs/                  protocolo MQTT do rosto
versions/              versões salvas do desenho (v4 a v7), com medidas e imagens
assets/polyhaven/      móveis e texturas CC0 do Poly Haven, usados na sala
```

Estado: simulação e as primeiras peças para imprimir. Nenhuma peça foi comprada ainda. O andar de verdade vai sair de
treino em simulação; as animações daqui são feitas à mão.

## Gerar o droid

Precisa do Blender (5.x).

```bash
blender -b -P blender/build_droid.py -- --render
```

Sem `--render`, só gera o `.blend` (~2 s). Com, também renderiza as vistas e a cabeça
em cada humor (~30 s). O `.blend` é sempre gerado de novo; para ajustar à mão, salve
com outro nome.

## Conferir o encaixe

```bash
blender -b -P blender/fit_check.py
```

Coloca as peças reais da lista `params.json → parts` (computador, bateria, placa,
sensores, telas, servos) dentro da carcaça e diz:

1. se cada peça cabe, com 2 mm de parede;
2. se alguma peça encosta em outra ou nos servos;
3. se os servos do quadril batem em algo em todo o movimento (yaw e roll);
4. se a base de carga passa entre as pernas com ele sentado, e qual o maior raio de bobina que cabe.

O resultado vai para `fit/relatorio.json`. Com `-- --render`, renderiza a vista por dentro.

## Imprimir

```bash
blender -b -P blender/pecas.py
```

Gera os STL do primeiro protótipo (cabeça e pescoço numa base de bancada) e os suportes
do quadril, e confere até onde cada junta gira sem as peças baterem. Lista, material e
montagem em [pecas/README.md](pecas/README.md).

## Quanto custa

```bash
python3 orcamento/calcular.py
```

Soma [orcamento/itens.json](orcamento/itens.json) em reais, com o imposto de importação de
2026. Hoje dá ~R$ 3.900 pelo robô completo e ~R$ 1.500 pelo protótipo da cabeça. Vários
preços ainda são estimativa; cada item diz de onde veio.

## Animar

```bash
blender -b -P blender/animate_droid.py              # 30 s de movimentos e expressões
blender -b -P blender/animate_droid.py -- --andar   # caminhada
```

A animação da sala está em [anim/](anim/animar_sala.py): ele acorda na base, anda,
conversa, fica com pouca bateria e volta sozinho para carregar. As falas são geradas
localmente com o OmniVoice e não ficam no repositório (são um clone de voz).

## Rosto

O firmware em [firmware/face](firmware/face/README.md) desenha os olhos e ouve três
tópicos MQTT: estado da conversa, humor e volume da fala. O mesmo código de desenho
roda num simulador no Mac. Protocolo em [docs/protocolo-rosto.md](docs/protocolo-rosto.md).

## Posar no Blender

Cada parte é filha de um osso do esqueleto `Droid_rig`, um por segmento: `thigh`,
`shin`, `foot` (`.L` e `.R`), `neck`, `neck2`, `head` e as antenas. No Blender,
selecione o `Droid_rig`, entre no Pose Mode e gire os ossos. Os servos de cada junta
estão em `params.json → servos`.

## Licença

**Uso não comercial.** O Rémige é aberto para estudar, montar e modificar, mas não pode ser
vendido nem usado comercialmente sem autorização do autor.

- **Código** (scripts do Blender, simulação, treino, firmware, ferramentas): [PolyForm Noncommercial 1.0.0](LICENSE).
- **Hardware e desenho** (`params.json`, peças geradas, carcaça, placas, ficha, renders e vídeos): [CC BY-NC-SA 4.0](LICENSE-HARDWARE).

Até 29/11/2026 o projeto saiu sob MIT e CERN-OHL-P; as versões a partir daí seguem as licenças acima.

## Créditos

Móveis e texturas da sala: [Poly Haven](https://polyhaven.com), licença CC0.
