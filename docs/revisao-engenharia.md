# Revisão de engenharia independente: Rémige v8.2

Data: 29/11/2026. Escopo: mecânica, quedas, servos, simulação, locomoção, levantar-se,
energia, compra. Nenhuma peça existe; tudo abaixo é sobre o projeto e o modelo.

**Legenda da evidência:** **[C]** confirmado (ficha ou código), **[K]** calculado (conta
abaixo, reproduzível), **[E]** estimado (hipótese não medida), **[?]** desconhecido.

## O que foi examinado

| Fonte | Examinado |
|---|---|
| `params.json` (v8.2), lista `parts` com massas | sim |
| `sim/remige_fisica.xml` e `sim/gerar_mjcf.py` (massas, atuadores, contatos) | sim |
| `gpu/andar_mjx.py` (treino: atraso, variações, recompensa) | trechos de randomização e recompensa |
| `sim/provas/*.json` (prova dos portões), `sim/relatorio.json` (torque estático) | sim |
| `docs/prontidao.md`, `docs/quedas.md`, `docs/levantar.md` | sim |
| `pecas/README.md`, `pecas/relatorio.json` (volumes dos STL) | sim |
| `fit/relatorio.json` (encaixe, folgas) | sim |
| `pcb/v0/README.md`, `pinos.json` | sim |
| `orcamento/itens.json` | sim |
| `firmware/face/lib/servo/servo_bus.cpp` | só a ordem dos bytes STS/SCS |
| Ficha Feetech STS3215 7,4 V, versão A/0 de 10/04/2020 ([core-electronics](https://core-electronics.com.au/attachments/uploads/sts3215-smart-servo-datasheet-translated.pdf)) | sim, páginas 3 a 6 |
| Página Waveshare ST3215 (versão 12 V) ([wiki](https://www.waveshare.com/wiki/ST3215_Servo)) | sim |
| Ficha do SCS0009 | **não obtida** (páginas da Waveshare em 404) |
| Peças de coxa, canela, pé, estrutura do tronco | **não existem**: só cabeça, pescoço e suportes do quadril têm STL |
| Esquema elétrico | não existe (a v0 sai da tabela direto para a placa) |
| Runtime do andar (onde a política roda, frequência) | não existe |

### Dados da ficha do STS3215 7,4 V usados aqui [C]

| Grandeza | 6 V | 7,4 V |
|---|---|---|
| Tensão de trabalho | 4 a 7,4 V | |
| Velocidade sem carga | 0,238 s/60° (42 RPM) | 0,192 s/60° (52 RPM = 5,45 rad/s) |
| Torque de travamento | 16,5 kg·cm (1,62 N·m) | 19,5 kg·cm (1,91 N·m) |
| Corrente de travamento | 2,0 A | 2,5 A |
| Torque nominal | 4 kg·cm (0,39 N·m) | 5 kg·cm (0,49 N·m) |
| Corrente nominal | 500 mA | 650 mA |
| Corrente sem carga / parado | 130 / 6 mA | 150 / 6 mA |
| Resistência do motor | 2,5 Ω | |
| Kt (na saída) | 8 kg·cm/A = 0,78 N·m/A | |
| Redução, folga | 1:345, ≤ 0,5° | |
| Engrenagem, caixa, motor | cobre; PA+GF (plástico com fibra); motor com núcleo | |
| Massa | 55 ± 1 g | |
| Proteções de fábrica (ajustáveis) | **acima de 7,4 V ou abaixo de 4 V desliga**; travado acima de 80% por 2 s; corrente acima de 2 A por 2 s; acima de 70 °C | |
| Teste de vida | > 100.000 ciclos de ±60° com carga de **1/5 da trava** (0,38 N·m) | |

---

## A. Veredito executivo

**Classificação: não aprovado para a próxima fase (fabricação e compra do robô completo).**
A arquitetura geral (pato-droid de 44 cm, 13 STS3215, pernas de ave, política treinada por RL)
é **viável e deve ser mantida**; não recomendo refazer o robô. Os bloqueios são localizados e
corrigíveis, mas três deles invalidam o que se mediu até agora.

**É viável?** Sim, com ressalvas. O torque do joelho e a tensão da bateria são os únicos
pontos que pedem decisão de arquitetura; o resto é desenho de detalhe e modelo.

**O que impede a fabricação hoje:**

1. A simulação usa um servo ideal: 1,9 N·m em qualquer velocidade, sem limite de
   velocidade, sem aquecimento. A política atual pede combinações de torque e velocidade
   que o STS3215 não entrega [K]. A prova dos portões não diz nada sobre o robô real até isso
   mudar.
2. A elétrica está incompatível: a bateria 2S chega a 8,4 V e o STS3215 7,4 V **desliga de
   fábrica acima de 7,4 V** [C]. O SCS0009 está no mesmo barramento de 7,4 V sem ficha
   conferida [?]. O fusível de 7,5 A foi dimensionado para a placa de bancada (3 servos), não
   para 13.
3. Só cabeça, pescoço e suportes do quadril existem como peças. Coxa, canela, pé, tronco,
   mancais e caminhos de carga não estão desenhados, então não há o que imprimir para andar.

**Três maiores riscos:**

1. **Joelho acima do torque nominal em regime** (0,55 a 0,57 N·m eficazes contra 0,49
   nominal e 0,38 do teste de vida) [C/K], piorado pela massa provavelmente subestimada [E].
   Consequência: aquecimento, corte por proteção a 70 °C no meio do passo, desgaste das
   engrenagens de cobre.
2. **Quedas transmitindo pancada às engrenagens** do pescoço, acenar e quadril (2 a 4 vezes a
   trava na simulação) [K, ordem de grandeza], com o yaw do quadril sustentando a perna em
   balanço pelo eixo do servo.
3. **Sim-to-real**: a política atual cai em 100% das tentativas com 20 a 40 ms de atraso, e
   o atraso real do barramento mais o laço interno do servo deve ficar nessa faixa [E].

**O que corrigir primeiro (nesta ordem):** modelo do atuador na simulação → decisão de
tensão/servo → medir um servo real → massas de baixo para cima → só então treinar de novo.

**Continuar com a arquitetura atual ou revisar a estrutura?** Continuar, com quatro mudanças
de arquitetura (seção D): tensão e variante do servo, mancal no yaw do quadril, proteção
complacente da cabeça e do pescoço, e decisão sobre o roll da cabeça.

**Proposta de mudança na ordem dos portões.** Hoje o portão 4 (servo medido) vem depois de
três portões de simulação. Recomendo trazê-lo para o **início**: sem a curva real do servo,
passar nos portões 1 a 3 não prova nada, e cada rodada de GPU gasta orçamento treinando
contra um atuador que não existe. Comprar um ou dois servos de teste é a única compra que
recomendo agora; a decisão é sua.

---

## B. Matriz de riscos

Probabilidade e gravidade em escala qualitativa; não há base para números.

| # | Risco | Prob. | Grav. | Evidência | Prioridade | Ação |
|---|---|---|---|---|---|---|
| R1 | Simulação permite torque e velocidade impossíveis | certa | alta | [C] código e ficha | 1 | Modelo de atuador com curva torque × velocidade (D-S1) |
| R2 | Servos desligam com bateria cheia (8,4 V > 7,4 V) | certa com config. de fábrica | alta | [C] ficha 7-11 | 1 | Decidir tensão (D-E1) |
| R3 | SCS0009 queimado por 7,4 a 8,4 V | alta se a faixa for 6 V | média | [?] ficha não obtida | 1 | Confirmar ficha; trilho próprio regulado (D-E2) |
| R4 | Joelho superaquece e corta a 70 °C | média a alta | alta | [C/K] | 2 | Servo 12 V/3S ou braço menor; modelo térmico |
| R5 | Massa real 12 a 26% acima do modelo | alta | média | [E] volumes dos STL | 2 | Massas de baixo para cima; pesar |
| R6 | Engrenagem do pescoço/acenar quebra em queda | média | média (troca de servo) | [K ordem de grandeza] | 2 | Limitador de torque e para-choques |
| R7 | Yaw do quadril carrega a perna pelo eixo do servo | alta | alta | [E] desenho do quadril | 2 | Mancal de yaw no tronco |
| R8 | Tela/lente quebra na queda de frente | alta | média | [K] 175 a 245 N com 3 mm | 2 | Recuar telas atrás de aro de TPU |
| R9 | Política frágil a atraso | certa (medido) | alta | [C] prova: 100% de quedas | 2 | Atraso medido no servo real; treino com até 50 ms |
| R10 | Queda de tensão reinicia o computador no meio do passo | média | alta | [E] | 3 | Lógica com buck próprio, retenção e UVLO |
| R11 | Fusível/BMS/fios subdimensionados para 13 servos | alta | alta (fogo, apagão) | [K] 25 A com 10 travados | 3 | Arquitetura elétrica da seção C-8 |
| R12 | PETG perto do servo quente sofre fluência | média | média | [E] HDT do PETG ~70 °C | 3 | Limite térmico no firmware; material nos suportes |
| R13 | Não levanta de costas | certa no desenho atual | média | [C] estudo | 3 | Estudo dinâmico de rolar; fallback "pedir ajuda" |
| R14 | Calor do Qi + computador + bateria no tronco fechado | média | média | [E] | 3 | NTC no pack, cortar carga a 40 °C, caminho térmico |
| R15 | Orange Pi Zero 3W Pro indisponível/sem preço | média | baixa | [C] orçamento: "sem preço" | 4 | Plano B de computador |

---

## C. Problemas encontrados

### C-1. O atuador da simulação é ideal

1. **Evidência [C].** `remige_fisica.xml`: `<position kp="12" forcerange="-1.9 1.9">` em todas as
   juntas das pernas; nenhum `ctrlrange` de velocidade, nenhum modelo de tensão. A prova
   registra juntas a 5,7 rad/s (p99,5) e torque de pico de 51% da trava (0,97 N·m). A
   randomização "força dos servos" muda o `kp` (rigidez), não o torque máximo.
2. **Física.** Um motor CC com redução tem envelope aproximadamente linear:
   `ω_max(τ) = ω0 · (1 − τ/τ_trava)`, com ω0 = 5,45 rad/s e τ_trava = 1,91 N·m a 7,4 V [C].
   Tudo escala com a tensão da bateria no momento.

   | Torque pedido | ω máxima a 7,4 V [K] | Corrente [K] | Perda no cobre (I²R) [K] |
   |---|---|---|---|
   | 0,42 N·m (joelho parado) | 4,3 rad/s | 0,68 A | 1,2 W |
   | 0,56 N·m (joelho andando, eficaz) | 3,9 rad/s | 0,86 A | 1,9 W |
   | 0,97 N·m (pico da prova) | 2,7 rad/s | 1,39 A | 4,8 W |
   | 1,52 N·m (80% da trava, limite do portão) | 1,1 rad/s | 2,09 A | 10,9 W |

   (`I = τ/Kt + I0`, Kt = 0,78 N·m/A, I0 = 0,15 A, R = 2,5 Ω. Ignora perdas na redução e
   no driver, então é otimista.)

   A política pede ~6 rad/s, acima até da velocidade **sem carga**. Com a bateria a 7,0 V
   (meio da descarga), ω0 cai para 5,15 rad/s e a trava para 1,81 N·m [K].
3. **Consequência.** O andar treinado não é executável como está. No robô, a junta atrasa
   em relação ao comando exatamente nos picos, que é o que derruba políticas frágeis a atraso
   (C-6).
4. **Teste.** Bancada E2 (seção E): curva torque × velocidade × tensão de um servo real.
5. **Solução.** Trocar o atuador por um modelo com: limite de torque dependente da
   velocidade e da tensão; P interno do servo identificado (não o `kp` de 12 escolhido à
   mão); folga de 0,5°; quantização de 0,088°; atraso; estado térmico de primeira ordem que
   reduz o torque e corta a 70 °C como o servo real; corte por travamento (80% por 2 s).
   No MJX dá para fazer o envelope como `forcerange` recalculado a cada passo a partir de
   `qvel` (ou um atuador `general` com `biasprm` de amortecimento equivalente à força
   contra-eletromotriz: `kv ≈ τ_trava/ω0 = 0,35 N·m·s/rad`).
6. **Alternativa.** Penalizar na recompensa (como hoje, a partir de 4 rad/s) não basta: a
   política aprende a ficar perto do limite e o real não tem o limite "mole".

### C-2. Joelho acima do nominal em regime

1. **Evidência.** Simulação: 0,416 N·m parado em pé com os dois pés, 0,552 agachado,
   0,55 a 0,57 eficazes andando [C, sim]. Ficha: nominal 0,49, teste de vida a 0,38 [C].
2. **Física [K].** Em apoio simples, o joelho carrega o peso acima dele vezes a distância
   horizontal do joelho à linha de força (que passa perto do tornozelo):
   `τ ≈ (m − m_perna) · g · d`.

   | Massa | d = 3,0 cm | d = 4,5 cm | d = 5,8 cm (geometria v8.2) |
   |---|---|---|---|
   | 1,39 kg (modelo) | 0,32 N·m | 0,47 | 0,61 |
   | 1,55 kg | 0,36 | 0,55 | 0,70 |
   | 1,70 kg | 0,41 | 0,61 | 0,79 |

   Cada centímetro de braço vale ~0,11 a 0,13 N·m. O valor eficaz da simulação (0,56) bate
   com d ≈ 4,5 a 5 cm, ou seja, a conta simples explica o resultado.
3. **Consequência.** Com 1,9 W de cobre contínuo dentro de uma caixa de 45×25×35 mm presa
   em PETG, o joelho deve esquentar até o corte de 70 °C em minutos de andar [E: falta a
   resistência térmica, que é o que E2 mede]. O critério do portão 1 ("média abaixo de 40%
   da trava" = 0,76 N·m, e calculada **na média de todas as juntas**, 12%) esconde isso: o
   joelho fica sozinho em 29% e o critério nem olha para ele.
4. **Teste.** E2 com carga de 0,5 e 0,6 N·m até estabilizar a temperatura.
5. **Solução recomendada.** Servo STS3215 na versão 12 V com bateria 3S (D-E1): 30 kg·cm
   (2,94 N·m) a 12 V na mesma caixa [C, Waveshare], o joelho passa a usar ~19% da trava, perto
   da carga do teste de vida, e a corrente por N·m cai (Kt ≈ 2,94/2,7 ≈ 1,09 N·m/A [K]).
   **Correção depois do D-S1 (abaixo):** a versão 12 V dá margem de trava, mas **não** resolve o
   calor do joelho. Ela é mais lenta (45 RPM), então em velocidade alta entrega o mesmo torque
   que a de 7,4 V, e a perda no cobre por N·m fica parecida. O calor do joelho só cai mudando o
   andar e o braço do joelho.
6. **Alternativas e compromissos.**
   - **Reduzir o braço** (joelho mais perto da linha do tornozelo, menos agachado): de graça
     em custo, mas reduz o curso para amortecer e pode prejudicar o levantar (o estudo
     precisou das pernas dobrando). Exige novo estudo em `estudo_corpo.py`.
   - **Mola de assistência** em paralelo no joelho (torção ou elástico) compensando ~0,3 N·m
     na postura de andar: barato e leve, mas acrescenta rigidez que a simulação precisa ter, e
     a mola trabalha contra ao dobrar fundo.
   - **Só o joelho** com servo mais forte (classe 30 a 50 kg·cm): resolve o joelho, mas mistura
     tensões, aumenta massa na perna e não resolve R2.
   - Não recomendo trocar **todos** por servos maiores: tornozelo (0,08), quadril pitch (0,16)
     e pescoço (0,11) estão folgados no estático [C, sim].

### C-3. Massa e centro de massa subestimados

1. **Evidência.** `gerar_mjcf.py` usa 55 g para a casca da cabeça, 150 g para a do tronco,
   20 g de coxa, 15 g de canela, 30 g de pé, e não conta discos, parafusos, pinos e
   rolamentos. Os STL já gerados dão outro número [C volume, E densidade efetiva]:

   | Bloco | Modelo | De baixo para cima | Base |
   |---|---|---|---|
   | Cabeça | 168 g | 200 a 225 g | cascas 81,9 cm³ (×0,9 a 1,15 g/cm³ efetivo), antenas, lentes, cabos |
   | Tronco | 488 g | 550 a 640 g | casca de 126×152×106 mm em 1,5 a 2 mm, suportes internos, ímãs |
   | Pernas (2) | 630 g | 670 a 710 g | coxa/canela/pé reais ainda não desenhados |
   | Discos, parafusos, pinos (13 juntas) | 0 | 40 a 90 g | |
   | **Total** | **1,389 kg** | **~1,55 a 1,75 kg** (+12 a +26%) | |
2. **Física.** Torque de joelho, energia de queda e corrente sobem linearmente com a massa;
   o excesso na cabeça sobe o centro de massa, o que encurta o tempo para reagir e aumenta o
   torque do pescoço. A inclinação média de 10° do tronco na prova sugere que a política já
   compensa um centro de massa à frente.
3. **Consequência.** Os 18% do levantar e os 29% do joelho são otimistas.
4. **Teste.** E1: imprimir as peças já existentes e pesar; pesar 1 servo com disco e
   parafusos.
5. **Solução.** Gerar as massas a partir do volume dos STL (`pecas/relatorio.json`) com
   densidade efetiva medida, e randomizar massa e centro de massa **por corpo** (hoje só o
   tronco varia ±15%), com ±1 cm de deslocamento do centro de massa.

### C-4. Quedas: pancada nas engrenagens, telas e quadril

1. **Evidência.** `docs/quedas.md`: até ~940 N nas lentes, ~840 N no servo de roll do quadril,
   pescoço com 5,3 a 8,4 N·m (3 a 4 vezes a trava), roll da cabeça 4 a 13 vezes a trava
   do micro [K na simulação, ordem de grandeza].
2. **Física [K].** A energia total de uma queda de pé é ~2,3 a 2,6 J (centro de massa de
   0,24 a 0,26 m até ~0,07 m). Só a cabeça chega com ~0,5 a 0,7 J (0,17 a 0,24 kg a 2,5 m/s).
   Força média `F ≈ E/d`:

   | Distância que cede | Cabeça 0,73 J | Lado do quadril 0,68 J |
   |---|---|---|
   | 3 mm (PETG duro) | ~245 N | ~230 N |
   | 8 mm (TPU) | ~90 N | ~85 N |
   | 12 mm | ~60 N | ~57 N |

   Pico ~1,5 a 2 vezes a média. **Inércia refletida:** o motor gira 345 vezes mais rápido que a
   saída, então `J_refletida = J_motor · 345²`. Com J_motor de 2·10⁻⁸ a 2·10⁻⁷ kg·m² [E, não
   publicado], dá 0,002 a 0,024 kg·m², **da mesma ordem ou maior** que a da própria cabeça
   em torno do eixo do pescoço (~0,0025 kg·m² [K]). Quando a cabeça para de repente no chão,
   o trem de engrenagens precisa frear o rotor: é por isso que "soltar o servo" não ajuda e
   que o torque passa da trava. A trava **não** é a resistência das engrenagens a pancada; esse
   limite não é publicado [?].
3. **Consequência.** Dente quebrado ou espanado no servo do pescoço e do acenar, disco de PETG
   ovalizado, tela rachada, servo do quadril com a caixa (PA+GF) trincada.
4. **Teste.** E4 (pêndulo de bancada com cabeça falsa e servo descartável).
5. **Soluções, com carga absorvida e efeito colateral:**

   | Solução | Carga que absorve | Protege | Falha nova | Como testar |
   |---|---|---|---|---|
   | Aro de TPU 95A em volta de cada olho, saliente ≥ 6 mm, tela recuada 3 a 5 mm | impacto frontal na cabeça | telas, lentes, casca | aro descola; visual mais "grosso" | pêndulo E4 com acelerômetro |
   | **Limitador de torque no disco** do pescoço e do acenar (disco de atrito entre duas arruelas Belleville, calibrado para ~1,5× a trava ≈ 2,8 N·m) | pico torsional que viria do rotor | engrenagens | escorrega e perde a referência do ângulo; precisa de batente ou ímã + sensor Hall para rezerar | torquímetro na bancada; 50 batidas no pêndulo |
   | Para-choque de TPU substituível no servo de roll do quadril, na nuca e nas costas | impacto lateral e traseiro | caixa do servo do quadril, bateria | +15 a 30 g; desgaste | pêndulo lateral |
   | Antenas em TPU, ou presas por ímã (soltam e voltam) | impacto nas costas | microservos das antenas | antena perdida | queda de 30 cm só da cabeça |
   | Batentes macios no fim de curso das juntas | junta batendo no limite | discos, parafusos | — | curso forçado na bancada |
   | **Tirar o roll da cabeça** (bloco fixo no lugar do microservo) | elimina o elo de 0,22 N·m que leva 4 a 13× | — | perde a "inclinada de filhote" | — |
   | Bateria em berço fechado com espuma, fios com alívio de tensão | aceleração do pack | células, BMS | +10 g | E7 |

   **Peça fusível (quebra programada):** só no **disco do acenar**, se o limitador por atrito
   não couber: um anel de PETG com seção dimensionada para romper a ~2,5 a 3 N·m, sem fios
   passando por ele, com a cabeça ainda presa por um cabo de segurança interno para não cair
   pendurada nos fios. Precisa ser testada até romper 10 vezes com dispersão menor que ±20%;
   sem isso, não usar.

   O "encolher ao perceber a queda" do estudo continua válido para a casca da cabeça, mas
   transfere carga para o tronco e ainda passa o tranco pelo pescoço. Só vale com os itens
   acima.

### C-5. Caminhos de carga no quadril e nas juntas

1. **Evidência.** `params.json → leg.hip_stack`: "servo de yaw dentro do tronco (disco para
   baixo)"; o suporte A aparafusa no disco do yaw e segura toda a perna. Não há mancal [C].
   O pescoço e o acenar usam pino M3 no eixo traseiro do servo, o que é correto [C].
2. **Física [E].** Em apoio simples, o disco do yaw leva força axial de ~12 a 25 N (peso e
   dinâmica) e momento fletor de ~0,3 a 0,5 N·m (reação do chão com o pé deslocado 1,6 cm à
   frente e até ~2 cm de lado), mais 840 N em queda lateral. O eixo de saída do STS3215 foi
   feito para torque, com rolamento de esferas pequeno; capacidade radial e axial não é
   publicada [?].
3. **Consequência.** Folga crescente no yaw, perna balançando, disco espanando.
4. **Solução.** O yaw gira num **mancal** preso no tronco (rolamento de seção fina, ex.
   6805 de 25×37×7 mm, ou par de 684 com pista impressa), e o servo só transmite torque por
   um acoplamento. Regra geral para todas as juntas das pernas: **disco de um lado, pino do
   eixo traseiro do outro**, nunca balanço pelo disco.

### C-6. Atraso: a política atual não sobrevive

1. **Evidência [C].** Prova de 29/11: com atraso de 20 a 40 ms, 100% de quedas; empurrões,
   35%. O treino da rodada 2 sorteia 0 a 2 passos de atraso (até 40 ms a 50 Hz).
2. **Física [E].** Atraso real = ciclo de controle + escrita síncrona no barramento (~0,2 ms) +
   leitura sequencial de 10 servos a 1 Mbps (~3 a 5 ms) + IMU + inferência + laço interno do
   servo e folga de 0,5° (efetivamente 10 a 30 ms). Total provável de 15 a 45 ms.
3. **Solução.** Medir em E3 e treinar com o atraso medido +50%; o envelope de C-1 faz parte
   do mesmo problema.

### C-7. Simulação: outros pontos

| Item | Estado | Problema | Ação |
|---|---|---|---|
| Colisão | só pés, tronco e pernas entre si no treino | cabeça e pescoço atravessam o chão no andar; o estudo de quedas usa outro modelo | colisão do corpo inteiro (formas simples) no treino também |
| Atrito | 1,0 com variação | pisos domésticos com poeira ficam em 0,3 a 0,6 para PETG [E] | sola de TPU e variação de 0,3 a 1,2 |
| Massas | só o tronco varia | ver C-3 | por corpo, com centro de massa |
| IMU | ruído de 0,02 | o Microduck precisou de até 6° de IMU torta | viés e inclinação de montagem até 5° |
| Critério de torque | média de todas as juntas | esconde o joelho | por junta: eficaz em 60 s ≤ 80% do nominal **e** temperatura simulada < 60 °C após 10 min; pico dentro do envelope |
| v8.1 × v8.2 | política da rodada 1 testada na v8.2: 0,7% de quedas | coerente [C] | sem ação além de regenerar o MJCF após mudanças |
| Folga, quantização | ausentes | ver C-1 | incluir |

**Experimentos para separar causas (no simulador, baratos):** rodar a prova atual seis vezes,
mudando **um** fator por vez para o valor "real pessimista": (a) envelope torque × velocidade,
(b) atraso de 30 ms, (c) massa +20% com centro de massa 1 cm à frente, (d) atrito 0,4,
(e) IMU com 3° de viés, (f) folga de 0,5°. Quem derrubar a taxa de sucesso mais que 10 pontos
é o próximo a atacar. Falha que só aparece com (a) ou (c) é de **projeto mecânico ou atuador**;
falha que aparece com (b), (d), (e) ou (f) e some com mais treino é de **política**; falha
que muda entre física leve e precisa é de **física do simulador**.

### C-8. Elétrica

1. **Evidência.** Bateria 2S1P 18650 (8,4 V cheia) [C params]; STS3215 7,4 V com proteção de
   fábrica acima de 7,4 V [C ficha]; placa v0: "servos puxam direto dos 7,4 V, atrás de um
   fusível de 7,5 A", com 3 STS3215 e 3 SCS0009 no mesmo barramento [C]. O firmware já trata a
   ordem dos bytes de STS e SCS [C], então o problema é só de tensão.
2. **Física [K].**
   - **Tensão.** Com a bateria cheia, os servos de fábrica entram em proteção. Subir o limite
     no registrador faz o motor trabalhar 13,5% acima da tensão máxima da ficha: trava ~2,17 N·m,
     corrente de travamento ~2,84 A e ~20 W no enrolamento travado.
   - **Corrente.** 10 servos de perna travados: 25 A; os 13: 32,5 A. Andando, a soma deve
     ficar em 3 a 6 A com picos de 10 a 15 A [E, sem dado de corrente por junta da simulação].
   - **Fusível de lâmina 7,5 A** (curva típica de catálogo, conferir na ficha do modelo
     escolhido): a 200% (15 A) abre em ~0,15 a 5 s; a 350% (26 A) em ~0,02 a 0,5 s. Para o
     robô completo ele abre em pico legítimo de levantar e é lento demais para proteger um
     cabo fino de servo.
   - **Conector do servo** (5264, 2,5 mm): ~3 A por contato é o típico dessa família [E].
     Encadear 5 servos de uma perna num cabo só põe toda a corrente da perna no primeiro
     conector.
   - **Queda no pack:** 40 a 60 mΩ de 2S [E] dão 0,4 a 1,2 V a 10 a 20 A. Se a lógica estiver no
     mesmo trilho sem retenção, o computador reinicia no meio do passo.
   - **BMS 2S barato** costuma cortar em 3 a 10 A: corta o robô inteiro num levantar.
3. **Arquitetura recomendada.**

   ```
   Pack 3S (12,6 V cheia, 9,0 V vazia), células de 20 A contínuos (ex.: Molicel P28A, LG HG2)
     → BMS 3S ≥ 20 A com NTC no pack
     → chave geral 20 A (física, acessível por cima) → fusível principal 15 A (lâmina)
     → MOSFET de corte dos servos (comandado pelo ESP32 e por botão de emergência)
        ├─ perna E: fusível 5 A → distribuidor → 5 servos em estrela (2 ramos)
        ├─ perna D: fusível 5 A → idem
        └─ pescoço: fusível 3 A → 3 STS3215
     → buck 5 V 5 A com diodo + 470 µF de retenção e corte por subtensão → Orange Pi, ESP32, telas, som
     → regulador 6 V 2 A (se o SCS0009 for de 6 V) → roll da cabeça e antenas
   Fios: 18 AWG do pack aos fusíveis; 20 AWG por perna; cabos dos servos só para 1 servo cada.
   Medição: shunt de 5 mΩ no trilho dos servos e corrente lida de cada servo (a ficha informa).
   ```

   **Opções para a tensão (decisão principal):**

   | Opção | Como | Prós | Contras |
   |---|---|---|---|
   | **A (recomendada)** | STS3215 **12 V** (30 kg·cm) + 3S Li-ion | faixa 6 a 12,6 V [C Waveshare] cobre 3S cheia; ~1,5× torque; resolve C-2 e R2 juntos; menos corrente | +1 célula (~48 g, ~R$ 45); bateria maior no tronco (refazer encaixe); conferir ficha da Feetech da variante 12 V e preço |
   | B | STS3215 7,4 V + 2S + buck de ~7,2 V e 20 A só para os servos | mantém servos e bateria | regulador de 20 A ocupa espaço e esquenta; quando a bateria cai abaixo de 7,2 V não há regulação; não resolve o joelho |
   | C | STS3215 7,4 V + 2S **LiFePO4** (7,3 V cheia) | intrinsecamente dentro da faixa; química mais segura | ~45% menos energia; tensão média 6,4 V tira ~14% do torque [K]; piora o joelho |
   | D (não recomendada) | subir o limite de tensão do servo | custo zero | fora da ficha; mais calor justo no servo que já está no limite |

4. **Autonomia [E, potências não medidas]:** computador + rosto ~6 W; servos parados em pé
   12 a 20 W; andando 25 a 35 W. Com 22 Wh (2S) a 85% útil: ~30 min andando, ~1 h em pé,
   ~3 h sentado com servos soltos. Com 3S (~33 Wh): ~45 min, ~1,5 h, ~4,5 h. Consequência de
   projeto: o robô deve **sentar e soltar os servos** sempre que parado.
5. **Segurança operacional.** Watchdog no ESP32: sem comando por 100 ms → pose segura
   agachada com torque limitado; sem comando por 1 s → corte do MOSFET. Detecção de
   travamento por software em 0,5 s (o servo só corta em 2 s). Carga sem fio desligada acima de
   40 °C no pack; nunca carregar em pé.

### C-9. Estrutura impressa

1. **Evidência.** PETG, 3 a 4 perímetros, 25% giroide [C README]; discos com 4 × M2 em raio
   de 8 mm [C]; peças de perna e tronco inexistentes.
2. **Contas [K].** No disco, força por parafuso `F = τ/(4·r)`; pressão de contato no furo
   `F/(d·t)`:

   | Torque | Força por parafuso | Pressão (furo M2, parede 3 mm) | Parede 4 mm |
   |---|---|---|---|
   | 1,9 N·m (trava) | 59 N | 10 MPa | 7 MPa |
   | 4,0 N·m (queda, mediana amortecida) | 125 N | 21 MPa | 16 MPa |
   | 8,4 N·m (queda dura) | 262 N | 44 MPa | 33 MPa |

   A tensão de escoamento do PETG impresso fica em ~40 a 50 MPa no plano das camadas e bem
   menos entre camadas [E, depende do filamento; medir em E5]. Em regime (trava) há folga de
   ~4×; numa queda dura, o furo escoa e ovaliza, e a folga da junta cresce.
3. **Temperatura.** O PETG amolece perto de 70 a 80 °C [E, HDT do filamento]. O servo pode
   chegar a 70 °C antes de cortar. O berço do servo do joelho vai trabalhar quente e
   carregado: fluência.
4. **Critérios propostos (seção D-M5).** Fadiga: a 2 passos/s, 1 hora andando são ~7.200
   ciclos por perna; 100 horas, ~720 mil. Projetar as peças de perna para tensão de pico em
   marcha ≤ 20% da resistência medida no corpo de prova na mesma orientação (regra
   conservadora para plástico impresso sem curva S-N), e ≤ 60% no impacto ocasional.
5. **Solução.** Disco metálico da Feetech com insertos de latão a quente; parede mínima de
   4 mm nos discos; camadas paralelas à direção da carga de flexão (o pescoço já foi pensado
   assim); berços dos servos com ventilação; se E5 mostrar fluência a 60 °C, imprimir só os
   berços das pernas em PA-CF ou ASA. Todas as peças com parafusos (sem cola) para trocar sem
   reconstruir.

### C-10. Levantar-se

1. **Evidência [C].** Caminho de bruços quase estático a 18% da trava, começando deitado reto,
   conferido peça a peça; nenhum caminho de costas em nenhuma variante; sem dinâmica.
2. **Física.** Estático não é suficiente: passar de uma pose para outra com velocidade
   pede o torque estático mais a inércia; com massa +20% e o pico dinâmico, os 18% podem virar
   30 a 45% [E], ainda dentro da trava mas fora do regime, e por pouco tempo, o que é aceitável.
   De costas, o tronco de fundo plano e costas largas é estável: falta um momento para rolar.
   O roll do quadril (10°/20°) e o yaw (±25°) são curtos para "chutar" para o lado.
3. **Solução em duas partes.**
   - **Antes de imprimir o tronco:** desenhar as **costas** para não serem estáveis
     deitadas: aresta central ou duas facetas laterais em ângulo (o tronco já é facetado,
     então isso preserva o visual), com o centro de massa deitado acima da aresta. Usar a
     cabeça e o pescoço (−90° a 50°) como alavanca para virar de lado, e de lado para de bruços.
     Testar com o estudo estático e depois com uma política de recuperação em MJX.
   - **Se não fechar:** de costas, o robô se protege (encolhe a cabeça), avisa a Valentina e
     pede ajuda. É uma solução legítima para um robô doméstico e não muda o hardware.
   Nunca apoiar o peso em telas, antenas ou no microservo do roll.

---

## D. Alterações propostas

### Atuador e elétrica
- **D-E1.** Decidir entre opção A (STS3215 12 V + 3S) e B (7,4 V + buck). Recomendo A,
  depois de E2 com um servo de cada.
- **D-E2.** Trilho próprio regulado para os microservos; confirmar a ficha do SCS0009.
- **D-E3.** Distribuição em estrela por perna, fusíveis por ramo, chave geral, MOSFET de
  corte, buck da lógica com retenção e UVLO (C-8).
- **D-E4.** Placa v0: trocar o fusível de 7,5 A por um adequado à corrente da cabeça e
  separar o barramento dos microservos antes de ligar os SCS0009.

### Geometria
- **D-G1.** Mancal no yaw do quadril; disco + pino traseiro em todas as juntas de perna.
- **D-G2.** Olhos recuados 3 a 5 mm atrás de aro de TPU saliente ≥ 6 mm.
- **D-G3.** Costas facetadas instáveis deitadas (C-10).
- **D-G4.** Estudar o braço do joelho (3 a 4,5 cm) junto com o levantar; manter a pelve baixa.
- **D-G5.** Desenhar coxa, canela, pé e estrutura interna do tronco a partir do `params.json`,
  com o `fit_check` atual.

### Material
- **D-M1.** TPU 95A em aros, para-choques, antenas e sola.
- **D-M2.** Discos metálicos com insertos de latão; parede ≥ 4 mm nos discos.
- **D-M3.** PA-CF ou ASA nos berços dos servos das pernas se E5 mostrar fluência.
- **D-M4.** Bateria em berço fechado com espuma; alívio de tensão em todos os cabos.
- **D-M5.** Critérios: estático e regime ≤ 25% da resistência medida (FS 4, pela incerteza do
  material impresso e anisotropia); fadiga ≤ 20%; impacto ocasional ≤ 60% (FS 1,7, falha
  aceitável porque a peça é trocável); deformação na ponta do pé ≤ 1 mm com o peso todo em um
  pé; nenhuma peça carregada só entre camadas.

### Cabeça
- **D-H1.** Limitador de torque nos discos do pescoço e do acenar, com referência para rezerar.
- **D-H2.** Roll da cabeça: na v1, bloco fixo no lugar do microservo (mesma interface, volta
  depois). A expressão fica com antenas, olhos, acenar, girar e pescoço. Se a inclinação for
  essencial para você, alternativa: eixo do roll passando pelo centro de massa da cabeça,
  batentes de TPU e limitador, validado no pêndulo E4.
- **D-H3.** Reduzir massa da cabeça: casca de 1,2 mm com nervuras em vez de parede grossa;
  meta ≤ 200 g medidos.

### Simulação e controle
- **D-S1.** Atuador com envelope, tensão, P identificado, folga, quantização, térmico e
  proteções (C-1).
- **D-S2.** Massas de baixo para cima e randomização por corpo (C-3).
- **D-S3.** Colisão do corpo inteiro no treino; atrito 0,3 a 1,2; IMU com viés (C-7).
- **D-S4.** Critérios do portão 1 por junta (C-7) e envelope como limite duro.
- **D-S5.** Atraso medido +50% (C-6).
- **D-S6.** Os seis experimentos de um fator só (C-7), antes da próxima rodada de GPU.

---

## E. Plano de validação

Nenhum teste destrutivo com o robô completo; nenhuma queda livre do robô inteiro.

| # | Objetivo | Equipamento | Procedimento | Mede | Aprova se | Para se |
|---|---|---|---|---|---|---|
| E0 | Separar causas na simulação | Mac | os seis fatores de C-7, um por vez | % de sucesso por fator | lista de causas ordenada | — |
| E1 | Massa real | balança de 0,1 g, impressora | imprimir cabeça, pescoço e suportes do quadril; pesar com servos, discos e parafusos | g por peça, densidade efetiva | modelo atualizado ±5% | — |
| E2 | Curva do servo (de cada variante) | 1 servo, adaptador USB do barramento, fonte de bancada com limite de corrente, braço de 10 cm com pesos, termopar | degraus de posição com carga de 0 a 1,2 N·m; tensões 6, 7,4, 8,4 (ou 9 a 12,6); manter 0,5 e 0,6 N·m até estabilizar | ω × τ × V, corrente, temperatura × tempo, resposta ao degrau | dados ajustam o modelo com erro < 10% | > 65 °C na caixa; cheiro; ruído de engrenagem |
| E3 | Atraso e folga | o mesmo, IMU/encoder externo ou câmera de 240 fps | comando em degrau e senoide de 1 a 8 Hz; folga com braço e relógio comparador | atraso total, banda, folga | atraso conhecido ±5 ms; folga ≤ 0,5° | — |
| E4 | Pancada na cabeça e no pescoço | cabeça falsa de mesma massa (sem telas), pêndulo de bancada, servo descartável, acelerômetro | soltar de alturas crescentes até 0,7 J; com e sem aro/limitador | pico de aceleração, escorregamento, dano | ≥ 50 batidas a 0,7 J sem dano com proteção | dente quebrado, trinca |
| E5 | Peças impressas | corpos de prova nas orientações reais, pesos, estufa a 60 °C | tração/flexão até romper; fluência 24 h a 60 °C carregado; arrancamento do inserto | resistência, deformação | critérios D-M5 | — |
| E6 | Atualizar modelo e rodar portões | GPU | D-S1 a D-S5; portões 1 a 3 | prova | portões com o modelo novo | — |
| E7 | Elétrica | pack, BMS, fusíveis, carga eletrônica ou 4 servos travados | travar 1, 2, 4 servos; medir queda na lógica; disparar o corte | tensão na lógica, tempo de abertura, temperatura dos fios | lógica não reinicia; fusível de ramo abre < 1 s com 2 travados; fios < 60 °C | fumaça, BMS desarmando em uso normal |
| E8 | Pernas na bancada | uma perna montada, presa no ar | ciclos de marcha 30 min | temperatura, folga, parafusos | < 60 °C, folga sem aumento | — |
| E9 | Equilíbrio | robô com cabo de segurança | em pé → transferir peso → passo isolado → marcha lenta → contínua → empurrões crescentes | quedas, temperatura | critérios do portão 5 | queda que bate a cabeça |
| E10 | Levantar | robô em colchonete com cabo | de bruços, depois de lado, depois de costas | sucesso, torque/corrente | 9 de 10 de bruços | corrente de travamento > 0,5 s |

Dependências: E0 e E1 já. E2 e E3 dependem de 1 a 2 servos. E6 depende de E1 a E3. E4 e E5
podem correr em paralelo com E6. E7 antes de energizar 13 servos. E8 → E9 → E10.

---

## F. Decisão de compra

| Pode comprar agora (decisão sua) | Depende de validação | Não comprar ainda |
|---|---|---|
| 2 STS3215 12 V e adaptador USB do barramento (~R$ 250 a 350 [E]) para E2, E3 e E4 (aprovado em 29/11) | 13 servos (depende de E2 e da opção A/B) | bateria, BMS, carregador e Qi (dependem de 2S × 3S) |
| Filamento PETG e TPU para E1, E4, E5 | Orange Pi Zero 3W Pro (preço e disponibilidade; runtime ainda não definido) | PCB v0 na fábrica (fusível e trilho do SCS0009 a mudar) |
| Balança de 0,1 g, termopar, se não tiver | telas, câmera, ToF (sem risco técnico, mas sem pressa) | microservos SCS0009 sem ficha confirmada |

Isso contraria a regra atual de "nada antes do ok do treino". Minha recomendação é abrir essa
única exceção porque o ok do treino não tem valor sem a curva do servo; se preferir manter a
regra, o E0 e o D-S1 com os números da ficha já reduzem bastante a incerteza sem gastar nada.

---

## G. Próximas ações

1. **D-S1** com os números da ficha (envelope, tensão, térmico) e **D-S4** (critérios por
   junta); rodar a prova da política atual de novo. Custo zero, no Mac.
2. **E0**: os seis experimentos de um fator só.
3. Decidir **2S × 3S** e a variante do servo (pede E2 para fechar com segurança).
4. **E1 + D-S2**: massas reais das peças que já existem.
5. **E2 e E3** com um servo de cada variante (se você aprovar a compra).
6. Desenho: mancal do yaw (D-G1), olhos recuados (D-G2), costas (D-G3), decisão do roll
   da cabeça (D-H2), limitador do pescoço (D-H1).
7. Só então a rodada 2 na GPU, com o modelo novo.

## Resultado do D-S1: a política atual com o servo real (29/11/2026)

`sim/servo.py` limita o torque de cada junta ao envelope do STS3215 (trava e velocidade
proporcionais à tensão, queda de tensão no pack, corte por sobrecarga e por sobretensão) e
estima o calor de cada junta. A prova ganhou `--servo ideal|7v4|12v`, `--bateria` e `--carga`, e
três critérios por junta no lugar do "torque médio de todas as juntas": torque eficaz da pior
junta ≤ 80% do nominal, temperatura em regime ≤ 60 °C (estimada) e no máximo 5% do tempo no
limite do servo. Política: `gpu/pesos_iniciais.npz`, 300 tentativas por prova.

```bash
uv run --no-project --with mujoco --with gymnasium --with stable-baselines3 python -I sim/prova.py gpu/pesos_iniciais.npz --servo 12v --carga nominal
```

| | Ideal | 7,4 V, 2S nominal | 12 V, 3S nominal | 12 V, 3S vazia (9 V) |
|---|---|---|---|---|
| Quedas (prova normal) | 0,7% | 0,7% | 0,7% | 1,7% |
| Joelho: torque eficaz (pior lado) | 0,57 N·m | 0,67 | 0,66 | 0,71 |
| Joelho: perda no cobre | 2,3 W | 3,1 W | 2,9 W | 3,2 W |
| Joelho: temperatura em regime [E] | 94 °C | 112 °C | 108 °C | 115 °C |
| Joelho: tempo no limite do servo | 0% (não existe limite) | 17% | 19% | 23% |
| Parado: deriva em 20 s | 7 cm | 17 cm | 23 cm | 21 cm |
| Estresse: quedas | 98% | 98% | 98% | 100% |
| Só servo 30% mais fraco | 2% | **50%** | 7% | **95%** |
| Só atraso de 20 a 40 ms | 100% | 57% | 65% | 97% |
| Tensão mínima no servo | — | 6,9 V | 10,5 V | 8,4 V |

O que isso mostra:

1. **A política anda no servo real, mas fora do que ele aguenta por muito tempo.** O joelho
   passa 17 a 23% do tempo encostado no limite do servo, e a perda no cobre (2,9 a 3,2 W) daria
   bem mais que os 70 °C de corte. A temperatura absoluta depende de uma resistência térmica
   **estimada** (25 K/W, 35 °C dentro do robô): o número exato sai do E2; a comparação entre
   colunas não depende dele.
2. **A versão 12 V não resolve o calor do joelho**, ao contrário do que eu tinha escrito em C-2.
   Ela é mais lenta, e o joelho trabalha rápido. O que ela resolve: a tensão da bateria, e a
   margem de trava, que é o que mais pesa quando o servo fica fraco (7% de quedas contra 50%)
   e em quedas e no levantar. A decisão por 12 V + 3S continua certa, pelo motivo certo.
3. **A maior parte do torque do joelho é do jeito de andar, não do peso.** Separando o torque
   do joelho: média de 0,30 a 0,41 N·m (o peso) e parte que varia de 0,49 a 0,55 N·m (o passo).
   Uma mola que compense o peso tiraria só ~20% do valor eficaz. Parado, a política marcha
   no lugar (2,3 pés levantados por segundo) e gasta quase o mesmo que andando (0,60 a
   0,67 N·m); se ela ficasse parada de verdade, o joelho ficaria em ~0,42 N·m constantes,
   que uma mola compensa.
4. **Com a bateria vazia (9 V), servo fraco derruba quase sempre (95%).** O robô precisa voltar
   para a base antes disso; 10,5 V é um corte razoável para andar.

**Consequência para o próximo treino (atualiza D-S1 a D-S5):**

- treinar já com `sim/servo.py` (variante 12 V, tensão sorteada de 10,5 a 12,6 V), também no
  MJX da GPU;
- punir o calor (perda no cobre de cada junta) em vez do torque ao quadrado de todas as juntas;
- parado de verdade: os dois pés no chão e o joelho imóvel (hoje ele marcha);
- só depois, se o joelho ainda passar do limite: braço do joelho menor (D-G4) e, então, mola.

O modelo ainda não tem folga de 0,5°, quantização de 0,088° nem o P interno do servo; isso
entra com as medidas do E2/E3.

## Treino com o servo real (29/11/2026)

O treino no Mac (`sim/treino/andar.py`) e o da GPU (`gpu/andar_mjx.py`) passaram a usar o
mesmo modelo de `sim/servo.py`:

- **servo STS3215 12 V**, com a tensão da bateria sorteada de 10,5 a 12,6 V e cada servo 0 a
  15% mais fraco que a ficha, a cada episódio;
- **custo do calor** no lugar do "torque ao quadrado": 0,05 ponto por W de perda no cobre, mais
  0,5 ponto por W em que a média dos últimos ~2 s de uma junta passa de 1 W (o que daria
  60 °C em regime, pela resistência térmica estimada);
- **parado de verdade**: pé fora do chão custa 2 pontos (antes 0,5) e junta em movimento custa 5
  vezes mais;
- **atrito do chão** de 0,3 a 1,2 (antes 0,6 a 1,3), por causa do porcelanato.

A observação continua com 51 entradas, então a rodada começa dos pesos atuais
(`gpu/pesos_iniciais.npz`).

**Conferência:** com a mesma política, o MJX dá no joelho 0,565 e 0,661 N·m eficazes e 2,3 e
2,9 W, contra 0,568 e 0,663 N·m e 2,3 e 2,9 W no Mac: os dois modelos batem. O
`treinar_gpu.py --teste` roda no Mac com as versões fixadas da EC2 (jax 0.8.2, brax 0.14.2,
mujoco 4.0.1).

**Achado novo:** parado na pose de pé, sem mexer nada, o joelho já perde 1,2 a 1,3 W, acima do
limite de 1 W. Ou seja, nem ficar em pé quieto cabe no calor estimado, e o treino não resolve
isso sozinho: a pose em pé pesa demais no joelho. Aqui a mola de assistência (C-2) faz
sentido, porque parado o torque é quase constante (~0,42 N·m), ou então um braço de joelho
menor (D-G4). Até a medição do E2 isso é estimativa: com uma resistência térmica menor que
25 K/W, o limite sobe.

**Não testado:** se a política aprende com as regras novas. Na CPU do Mac o MJX faz ~1.600
passos/s, pouco demais para dizer algo. Isso só se vê numa rodada de GPU.

## Testes de desenho depois da rodada 5 (29/11/2026)

`sim/variantes_desenho.py` gera o modelo com medidas trocadas (sem mexer no `params.json`) e
mede, com o servo 12 V: (1) o corpo parado na pose de referência, sem política, e (2) a
política da rodada 5 andando, 20 tentativas por comando. A política foi treinada no corpo
atual, então (1) é o que decide o desenho; (2) só diz se ela ainda se vira sem novo treino.

| Variante | Incl. parado | Joelho parado | Quedas | Incl. andando | Joelho andando | Só empurrões |
|---|---|---|---|---|---|---|
| atual (joelho 5,8 cm atrás) | 3,1° | 0,42 N·m, 1,5 W | 3% | 11° | 0,56 N·m, 2,3 W | 42% |
| centro de massa 1 cm para trás | 2,6° | 0,39, 1,4 W | 18% | 13° | 0,49, 1,9 W | 70% |
| centro de massa 2 cm para trás | 2,2° | 0,36, 1,2 W | 31% | 15° | 0,44, 1,6 W | 84% |
| centro de massa 1 cm para a frente | 3,5° | 0,45, 1,7 W | 5% | 10° | 0,62, 2,6 W | 49% |
| joelho a 4,5 cm | 2,8° | 0,34, 1,2 W | 3% | 12° | 0,44, 1,6 W | 50% |
| **joelho a 3,5 cm** | 2,5° | **0,29, 1,0 W** | 2% | 13° | **0,36, 1,3 W** | 56% |
| joelho a 3,5 cm + centro de massa 1 cm para trás | 2,0° | 0,26, 0,9 W | 34% | 16° | 0,30, 1,0 W | 84% |

O que mostram:

1. **A inclinação de 11° não é do centro de massa.** Parado, o corpo atual fica a só 3°. Os
   11° são do jeito de andar que a política aprendeu (ela se inclina para a frente para
   andar). Puxar o centro de massa para trás piora tudo: ela se inclina ainda mais e cai mais.
   A hipótese que levantei antes (bateria mais para trás para corrigir a inclinação) **está
   descartada**; a inclinação se ataca no treino (custo de inclinação maior, ou medida
   relativa à vertical do apoio), não no corpo.
2. **A alavanca do joelho é a mudança de desenho que vale.** Com o joelho a 3,5 cm da linha do
   peso, parado ele fica em 1,0 W (no limite estimado, antes 1,5 W) e andando o torque cai
   36% (0,56 → 0,36 N·m), com a mesma política, sem treino novo, e sem cair mais. O preço:
   coxa de 89 → 79 mm e canela de 104 → 93 mm (a altura em pé é a mesma), o que encurta o
   agachamento e pode mudar o caminho de levantar de bruços. Antes de adotar: refazer o
   `estudo_corpo.py` (levantar) e o `fit_check.py` com o joelho novo.
3. **Quadril (limite da ação):** não dá para testar sem treinar, porque mudar a escala da
   ação muda o que a política atual faz. Hoje a ação do quadril vai até ±8,6° (abrir) e
   ±5,7° (girar), enquanto a junta permite 10°/20° e a peça 30°/23°. Fica para a próxima
   rodada de GPU, junto com o sinal de ritmo zerado no modo parado.

## Joelho mais curto: levantar e encaixe (29/11/2026)

Variantes `joelho_*` em `blender/variantes.py` (partem da v8.2; o `params.json` não mudou),
estudo de levantar em `sim/estudo_corpo.py`, encaixe com o `blender/fit_check.py` e andar
com `sim/variantes_desenho.py` (política da rodada 5, servo 12 V).

| Joelho atrás da linha do peso | 5,8 cm (atual) | 4,5 cm | 4,0 cm | 3,5 cm |
|---|---|---|---|---|
| Coxa / canela | 89 / 104 mm | 83 / 97 | 81 / 95 | 79 / 93 |
| Joelho parado | 0,42 N·m, 1,5 W | 0,34, 1,2 W | 0,32, 1,1 W | 0,29, **1,0 W** |
| Joelho andando | 0,56 N·m, 2,3 W | 0,44, 1,6 W | 0,40, 1,4 W | 0,36, 1,3 W |
| Quedas andando (sem treino novo) | 3% | 3% | 2% | 2% |
| Curso do quadril / joelho | −66/128°, −150/80° | −74/120, −150/86 | −78/116, −150/90 | −80/114, −150/92 |
| Levantar de bruços: torque | 18% da trava | 18% | 19% | 18% |
| Levantar de bruços: tronco no começo | **90° (deitado reto)** | 85° | 80° | 75° |
| Peças cabem, sem colisão, quadril livre, base de carga | sim | sim | sim | sim |

1. **Tudo cabe** em todas: nenhuma peça fora, nenhuma colisão, o quadril gira livre com
   3,2 mm de folga e ele ainda senta na base de carga.
2. **O levantar de bruços continua existindo e com o mesmo esforço** (18 a 19%), mas o
   começo piora: com o joelho mais curto, o caminho só começa com o tronco já levantado
   (75° a 85°) e não deitado reto (90°). Foi exatamente isso que a pelve baixa da v8.2
   resolveu. Subir o tronco mais 1 cm (`joelho_40_pelve_1cm`, `joelho_35_pelve_1cm`) **não**
   recupera: os dois começam a 80°.
3. **O compromisso é este:** cada centímetro a menos no joelho tira ~0,05 a 0,06 N·m parado
   (~0,15 W) e custa ~5° no começo do levantar. Só o de 3,5 cm fica dentro do limite de
   calor parado, e esse limite é estimado.

**Recomendação:** não mudar o `params.json` ainda. Decidir com a medição do servo (E2):
- se a resistência térmica real for menor que a estimada e 1,2 W parado couber, **4,5 cm**
  (perde só 5° no começo do levantar);
- se não couber, **3,5 cm**, e estudar o levantar com dinâmica (o empurrão da cabeça e do
  pescoço para sair de deitado reto até 75°), que o estudo estático não vê.

## Estrutura do tronco e mancal do quadril (v8.3, 29/11/2026)

Atende D-G1 (mancal no yaw) e parte de D-G5 (estrutura interna):

- `params.json → leg.hip_stack.bearing`: rolamento **6804-2RS** em cada yaw. O suporte A
  ganhou um cubo de 8 mm que passa pelo rolamento e aparafusa no disco do servo; o servo de
  yaw subiu 8 mm. O peso da perna e as pancadas passam pelo rolamento para a estrutura, não
  pelo eixo do servo.
- `pecas/tronco/chassi.stl`: duas sapatas com os rolamentos e o berço dos servos de yaw,
  travessas na frente e atrás (contornando a bateria) e uma torre que apoia o servo da base
  do pescoço entre as placas do garfo. 54,6 cm³ de PETG, malha fechada.
- Conferido: tudo cabe (fit_check), nenhuma colisão com as peças internas, o quadril gira
  inteiro com 3,2 mm de folga, a estrutura fica dentro da carcaça com 1,5 mm de parede, e ele
  ainda senta na base de carga. A física da simulação não muda (os eixos são os mesmos).
- Os suportes do quadril, as peças do pescoço e a estrutura agora aparecem no render e na
  janela da simulação.

- Pé impresso (`pecas/pe/`): sola plana e bota no servo do tornozelo, que antes ficava
  solto em cima do pé desenhado. Gira ±60° sem bater.

Falta: fixação da estrutura na carcaça e da bateria, peças estruturais de coxa e canela,
a mesma ideia (rolamento ou eixo apoiado dos dois lados) nas outras juntas, e conferir as
medidas do servo e dos furos com as peças na mão.

## Bateria 3S e massas de baixo para cima (29/11/2026)

**Correção de uma conferência minha.** A checagem da estrutura do tronco da v8.3 dizia
"nenhuma colisão com as peças internas", mas estava errada: ela só olhava se as faces se
cruzavam e não pegou as travessas atravessando a bateria nem uma parede do berço do pescoço
encostando no computador. Com uma checagem por pontos, apareceu; as travessas agora passam na frente e atrás da bateria e o
batente do servo do pescoço foi para a ponta da frente. Conferido de novo: nada atravessa
nada, a estrutura fica dentro da carcaça e o `fit_check` passa.

**Bateria 3S no projeto.** Três 18650 em triângulo (38 × 70 × 35 mm, ~155 g, ~33 Wh), no
mesmo lugar da 2S; cabe com folga entre os servos do quadril, a placa e a bobina.

**Massas.** `blender/massas.py` soma cada peça no corpo do MuJoCo que a carrega: catálogo
para o que se compra, volume dos STL (PETG com 80% de enchimento efetivo) para o que se
imprime, área × parede para as cascas, servo 61 g com disco e parafusos, e cabos. O
`sim/gerar_mjcf.py` passou a usar esse arquivo (`fit/massas.json`). **Tudo é estimativa até
pesar (E1).**

| Corpo | Modelo antigo | De baixo para cima |
|---|---|---|
| Tronco (com bateria, estrutura, 3 servos) | 488 g | 703 g |
| Cabeça | 168 g | 248 g |
| Pescoço + estágios da cabeça | 64 g | 139 g |
| Cada perna (pelve, coxa, canela, pé) | 315 g | 393 g |
| **Total** | **1,39 kg** | **1,88 kg (+35%)** |

O que pesa mais do que se supunha: bateria 3S (+50 g), servos com disco e parafusos (+6 g ×
16), a estrutura nova (57 g), a casca do tronco (171 g), a cabeça (casca de 85 g + telas e
lentes) e os pés impressos (42 g cada, mais o servo).

**Efeito, com o servo 12 V:**

| | Massas antigas | Massas novas |
|---|---|---|
| Joelho parado em pé (sem política) | 0,42 N·m, 1,5 W | **0,66 N·m, 2,9 W** |
| Inclinação parado | 3° | 5,7° |
| Política da rodada 5: quedas | 2,3% | **100%** |
| Joelho andando (até cair) | 0,56 N·m | 1,06 N·m |

A política da rodada 5 foi treinada com ±15% de massa só no tronco; com +35% no corpo todo,
ela não fica em pé. Isso pede treino novo com as massas novas, mas o número que mais importa
é o de parado: **só de ficar em pé, o joelho já usaria ~88% do torque nominal estimado da
versão 12 V e esquentaria bem além do limite**. Antes de outra rodada de GPU, vale atacar o
peso e o joelho juntos:

1. joelho mais perto da linha do peso (3,5 cm tirava ~30% do torque parado);
2. pés mais leves (hoje 42 g de plástico cada, longe do quadril mas somando no total);
3. casca da cabeça e do tronco mais fina com nervuras;
4. mola de assistência no joelho para a pose de pé;
5. sentar e soltar os servos sempre que parado.

## Joelho parado: geometria × mola × peso (29/11/2026)

`sim/variantes_desenho.py --parado`: o corpo com as massas novas, de pé na pose de
referência, servo 12 V, sem política (é o que o robô gasta só para ficar em pé). A mola é uma
mola de torção no joelho (k = 0,3 N·m/rad) que faz 0,15 ou 0,25 N·m na pose de pé, no sentido
que segura o peso (`params.json → leg.knee_spring`, opcional no `gerar_mjcf.py`). "Leve" tira
o que dá sem mudar o desenho: bolsões nos pés (−20 g cada) e cascas do tronco e da cabeça de
1,8 para 1,3 mm com nervuras (−71 g): 1,88 → 1,76 kg.

| Joelho (atrás da linha do peso) | Sem mola | Mola 0,15 | Mola 0,25 | Mola 0,25 + leve |
|---|---|---|---|---|
| 5,8 cm (atual) | 0,66 N·m · 2,9 W | 0,48 · 1,8 W | 0,37 · 1,3 W | 0,33 · 1,1 W |
| 4,5 cm | 0,56 · 2,2 W | 0,38 · 1,3 W | 0,27 · **0,9 W** | 0,23 · **0,75 W** |
| 3,5 cm | 0,48 · 1,8 W | 0,30 · **1,0 W** | 0,19 · **0,6 W** | 0,16 · **0,5 W** |

Limite estimado de calor: 1 W por junta. Nenhuma mudança sozinha resolve; a combinação sim.

- **Recomendação:** joelho a **4,5 cm** + **mola de 0,25 N·m** + **corpo mais leve**: 0,23 N·m e
  0,75 W parado, e o levantar de bruços perde só 5° no começo (85° em vez de 90°), contra 15°
  no joelho de 3,5 cm.
- A mola pesa poucos gramas e custa pouco, mas tem compromissos: ela ajuda a ficar em pé e a
  levantar, e atrapalha quando o joelho dobra para o outro lado (−0,66 N·m no fim do curso).
  O treino precisa tê-la desde o começo.
- **Aplicado em 30/11/2026** (decisão do usuário): joelho a −0,045 m, `leg.knee_spring`
  (k = 0,3 N·m/rad, 0,25 N·m em pé), casca da cabeça de 2 para 1,4 mm, casca do tronco
  estimada em 1,3 mm com nervuras, sola do pé de 6 para 4 mm com bolsões e a bota oca.
  Resultado medido no modelo:

  | | Antes | Depois |
  |---|---|---|
  | Massa total | 1,88 kg | 1,80 kg |
  | Joelho parado | 0,66 N·m · 2,9 W | **0,25 N·m · 0,8 W** |
  | Quadril parado | 0,16 N·m | 0,26 N·m |
  | Inclinação parado | 5,7° | 3,3° |
  | Levantar de bruços (sem contar a mola) | 18%, começa a 90° | 26% da trava de 7,4 V (~18% da de 12 V), começa a 85° |

  Tudo cabe (`fit_check`), a estrutura não encosta em nada, o tornozelo gira ±60° sem bater e
  o quadril gira com 3,2 mm de folga. Os pés caíram de 41 para 28 cm³ de plástico e a cabeça
  impressa de 82 para 62 cm³. As nervuras das cascas ainda não estão desenhadas: a massa delas
  é estimada (+10% de área).

## Mudanças no corpo sugeridas pelos treinos (30/11/2026)

`sim/variantes_desenho.py <política> 30 --fisica`: cada variante parada (sem política) e
andando com a política da rodada 9 aos 50 min (treinada no corpo atual), servo 12 V.

| Variante | Joelho parado | Joelho andando | Incl. andando | Só empurrões |
|---|---|---|---|---|
| v8.3 atual | 0,25 N·m · 0,82 W | 0,44 · 1,60 W | 6,7° | 11% |
| mola 0,35 | **0,14 · 0,48 W** | **0,39 · 1,38 W** | 7,4° | 17% |
| cabeça 180 g | 0,20 · 0,64 W | 0,37 · 1,28 W | 8,1° | 35% |
| pé +1 cm | 0,25 · 0,82 W | 0,43 · 1,59 W | 6,7° | 14% |
| mola + cabeça | **0,09 · 0,35 W** | **0,34 · 1,16 W** | 8,8° | 44% |
| mola + cabeça + pé | 0,09 · 0,35 W | 0,34 · 1,16 W | 8,8° | 43% |

- **Calor: sinal claro.** Mola mais forte e cabeça mais leve tiram calor do joelho parado e
  andando; juntas, −27% andando e o joelho parado fica em 0,35 W.
- **Empurrões e inclinação pioram, mas isso não vale como conclusão:** a política foi
  treinada no corpo atual e qualquer mudança de massa a tira do lugar (foi o mesmo com o
  centro de massa para trás). Só um treino no corpo novo diz se a robustez volta.
- **Pé +1 cm: nenhum efeito.** Descartado.
- Recomendação: mola de 0,35 N·m (barata, efeito claro) e cabeça mais leve, com uma rodada
  de treino para conferir os empurrões. A mola mais forte ainda precisa de conferência no
  levantar (o estudo do levantar ignora a mola).

**Aplicado em 30/11/2026:** mola de 0,35 N·m; casca da cabeça de 1,4 para 1,2 mm, visor de
1,5 para 1,2 mm e lentes como cascas finas (1,5 mm). Resultado: cabeça 236 → **218 g**, total
1,80 → 1,78 kg, joelho parado **0,12 N·m · 0,43 W**, inclinação parado 2,4°; tudo cabe. A meta
de 180 g não foi atingida só com cascas: o que sobra de grande na cabeça é o servo de girar
(STS3215, 55 g). Trocar por um microservo (~10 g) levaria a ~175 g, mas é a junta que leva
pancada nas quedas de lado e o microservo ainda não tem ficha conferida. **Decidido em 30/11/2026: mantém o STS3215 no girar
da cabeça** (cabeça fica em ~218 g).

**Vale trocar o girar da cabeça por um microservo? (`sim/girar_cabeca.py`, 30/11/2026)**

Fichas (lojas; a ficha da fábrica não foi aberta): SCS0009, 2,3 kg·cm (0,23 N·m) a 6 V,
engrenagem metálica 1:416, ~13 g, 4 a 7,4 V; STS3032, 4,5 kg·cm (0,44 N·m) a 6 V, engrenagem
metálica, ~20 g, 4,8 a 6 V, mesmo protocolo do STS3215.

| O que a junta pede | Torque | STS3032 (0,44) | STS3215 12 V (2,72) |
|---|---|---|---|
| Andando com o roteiro de humores (eficaz / pico) | 0,02 / 0,12 N·m | sobra 3,8× | sobra 23× |
| Peso fora do eixo (cabeça acenando e inclinada no limite) | 0,004 N·m | — | — |
| Queda, contato duro (mediana / p90) | micro 0,8–1,5 / 3–10 · STS 3–5 / 12–17 N·m | 2–3× / 7–23× a trava | 1–2× / 4–6× a trava |
| Queda com para-choque de 8 mm (mediana / p90) | micro 0,4–0,5 / 1,0–3,6 · STS 1,4–1,5 / 4,7–5,8 N·m | ~1× / 2–8× | ~0,5× / 1,7–2,1× |

(As duas faixas são as duas inércias de motor supostas.) Conclusões:

- **No uso normal o microservo sobra:** o centro de massa da cabeça fica quase no eixo de girar,
  então o peso quase não puxa; o que pesa é acelerar a cabeça.
- **Nas quedas ele não aguenta:** mesmo com para-choque, a pancada passa várias vezes a trava
  dele; o STS3215 fica perto da trava. A resistência das engrenagens a pancada é desconhecida
  nos dois.
- **Achado novo:** o girar da cabeça leva pancada forte nas quedas de lado (p90 de 12 a 17
  N·m com contato duro). Ele entra na lista do limitador de torque (embreagem), junto com o
  pescoço e o acenar.
- **Decisão mantida: STS3215 no girar.** A troca economizaria ~35 a 45 g na cabeça (menos calor
  no joelho), mas transforma a junta mais exposta a pancada de lado na mais fraca.

**Mola e levantar (estimativa, sem simulação dinâmica):** com k = 0,3 N·m/rad e 0,35 N·m em pé,
a mola empurra o joelho para esticar sempre que ele está dobrado para agachar (no fim do
curso, ~0,76 N·m). Isso ajuda a levantar e a ficar agachado; custa torque ao dobrar o joelho
com a perna no ar (a perna é leve) e ao manter as pernas dobradas deitado (~26% da trava do
servo de 12 V). Conferir no treino do levantar.

## Decisões do usuário (29/11/2026)

| Pergunta | Decisão | Consequência no projeto |
|---|---|---|
| Onde roda o andar | **ESP32-S3**, colado nos servos e na IMU; a Orange Pi cuida de câmera, voz e decisões e manda só o comando de velocidade | Laço curto e previsível; se o Linux travar, o ESP32 ainda equilibra e senta. A rede precisa caber e rodar a 50 Hz no ESP32-S3 (conferir tamanho e tempo de inferência). O atraso a medir em E3 é ESP32 → servo, sem o Linux no caminho. |
| Placa Linux | **Orange Pi Zero 3W** | O `params.json` e o orçamento dizem "Zero 3W **Pro** (RK3576)". Divergência registrada: confirmar o modelo exato antes de comprar e antes de mudar as medidas. |
| Tensão e servos | **STS3215 12 V + bateria 3S** (opção A) | Refazer o encaixe da bateria no tronco (+1 célula); trilho de 6 V para os microservos; buck da lógica a partir de 9 a 12,6 V. Conferir a ficha da Feetech da variante 12 V. |
| Roll da cabeça | **Essencial: fica** | Segue a alternativa de D-H2: eixo do roll passando pelo centro de massa da cabeça, batentes de TPU e limitador; validar no pêndulo E4 antes de montar a cabeça definitiva. Avaliar microservo mais forte que o SCS0009 se E4 reprovar. |
| Compra para medir | **Aprovada a exceção**: o portão 4 vem antes de mais treinos | Com a 3S decidida, basta a variante 12 V: 2 servos (um para E2/E3, um para E4, que pode ser danificado) e o adaptador USB do barramento. Nada é comprado por mim. |
| Autonomia | **30 a 45 min andando** | 3S1P de 18650 de ~3.000 mAh (~33 Wh) atende, desde que ele sente e solte os servos quando parado. |
| Pisos | **Porcelanato/cerâmica e tapete** | Atrito do treino de 0,3 a 1,2 (porcelanato com poeira é o caso baixo); sola de TPU; tapete pede contato mais macio no simulador, degraus de até ~1 cm (borda do tapete) e o pé subindo mais no passo para não prender. |

## Perguntas, por prioridade (respondidas acima)

1. Onde vai rodar a política do andar (ESP32-S3 ou Orange Pi) e a que frequência? Define o
   atraso e a arquitetura de comunicação.
2. Aceita 3S e servos 12 V (opção A)? Muda o tronco (bateria maior).
3. A inclinação da cabeça (roll) é essencial para a personalidade, ou pode sair na v1?
4. Quanto tempo de andar por carga você espera? Define a bateria.
5. Em que pisos ele vai andar (tapete, porcelanato, madeira)?
6. A exceção de compra de 1 a 2 servos para medir antes de treinar está aprovada?

## Limites desta revisão

Sem peças físicas, nenhuma conclusão é medida. Os torques de queda são da simulação existente e
valem como ordem de grandeza. A inércia do motor, a resistência das engrenagens a pancada, a
resistência térmica do servo, a ficha do SCS0009, a ficha Feetech da variante de 12 V e as
propriedades do filamento escolhido são desconhecidas e estão nos experimentos acima. As contas
de corrente ignoram as perdas na redução e no driver.
