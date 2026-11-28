# Protocolo do rosto

> Cópia do protocolo definido no repositório da Valentina, a assistente que publica estes tópicos. Aqui fica o lado de quem escuta: o firmware em `firmware/face`.

O rosto é um TFT redondo de 1,28" (GC9A01, 240×240) num ESP32. O ESP32 desenha
olhos e boca sozinho; a Valentina só diz **em que estado a conversa está**,
**como ela está** (humor) e, enquanto fala, **o volume da voz**. Nenhuma imagem
passa pela rede.

O estado e o volume vêm do laço de voz (`valentina voice`), esteja ele no Mac ou
no homelab. O humor vem do laço de voz e do daemon. O código fica em
`src/valentina/adapters/mqtt/face.py`; as regras de humor, em
`src/valentina/core/services/face_mood.py`.

## Ligar

No `.env` das máquinas que rodam o laço de voz e o daemon:

```
FACE_ENABLED=true
MQTT_HOST=<ip do broker>      # o mesmo do Tasmota (ADR-0014)
MQTT_PORT=1883
FACE_TOPIC=valentina/face     # padrão
```

`FACE_ENABLED` independe de `MQTT_ENABLED`, que liga só os sensores do Tasmota.

## Tópicos

| Tópico | Payload | QoS | Retido | Quando |
|---|---|---|---|---|
| `valentina/face/state` | `{"state": "<estado>"}` | 1 | sim | a cada mudança de estado |
| `valentina/face/mood` | `{"mood": "<humor>", "intensity": 0.7}` | 1 | sim | a cada mudança de humor |
| `valentina/face/level` | `"0"` a `"255"` (texto) | 0 | não | ~25 Hz durante a fala |
| `valentina/face/gesture` | `{"gesture": "nod"}` | 1 | não | um gesto de cabeça (só com corpo) |
| `valentina/face/look` | `{"yaw": 20, "pitch": -5, "seconds": 3}` | 0 | não | olhar para um ponto (só com corpo) |

`gesture` e `look` são para o corpo (Rémige), que tem pescoço; o rosto de uma tela
ignora os dois. Veja "Cabeça" abaixo.

### Estados

| `state` | Significa | Sugestão de rosto |
|---|---|---|
| `idle` | repouso, esperando a wake word | olhos calmos, piscar e olhar à toa |
| `awake` | acabou de ouvir a wake word (dura pouco) | olhos abrem, pequeno susto |
| `listening` | gravando a sua fala | olhos atentos, fixos no centro |
| `thinking` | esperando o LLM | olhar para cima ou para o lado |
| `speaking` | tocando a resposta | boca segue o `level` |
| `error` | o turno falhou | expressão confusa, volta ao `idle` no próximo estado |
| `offline` | laço de voz fora, sem microfone ou desligado | olhos fechados, dormindo |

Estado desconhecido deve ser tratado como `idle`: estados novos podem aparecer.

### Humores

O humor é independente do estado: dá para estar "falando feliz" ou "ouvindo
preocupada". `intensity` vai de 0 a 1 (sem o campo, 1). Humor desconhecido
deve ser tratado como `neutral`.

| `mood` | Olhos | Boca em repouso |
|---|---|---|
| `neutral` | abertos | sorriso leve |
| `happy` | pálpebra de baixo curva (olho sorrindo) | sorriso |
| `sad` | pálpebras caídas para fora, olhar baixo, azulado | boca para baixo |
| `surprised` | grandes | "o" |
| `angry` | pálpebras caídas para dentro, avermelhado | boca para baixo |
| `curious` | um olho maior que o outro | sorriso pequeno |
| `proud` | meio fechados e sorrindo, dourado | sorriso largo |
| `worried` | pálpebras um pouco caídas para fora | boca levemente para baixo |
| `sleepy` | mais da metade fechados | quase reta |

O desenho é procedural, como nos robôs da Anki: cada olho é um retângulo
arredondado recortado por uma pálpebra de cima (altura e inclinação) e uma de
baixo (curva). Cada humor é um conjunto desses números, e a troca de humor
interpola os números em vez de trocar imagens.

**De onde vem o humor hoje** (regras fixas, sem LLM; o humor volta ao neutro sozinho):

| Origem | Evento | Humor |
|---|---|---|
| laço de voz | saudação ao iniciar | `happy` 0,8 por 4 s |
| laço de voz | despedida | `happy` 0,7 por 3 s |
| laço de voz | outra voz na sala, ignorada | `curious` 0,7 por 3 s |
| laço de voz | três silêncios, vai dormir | `sleepy` 0,7 por 5 s |
| daemon | presença detectada (no máximo a cada 30 min) | `happy` 0,8 por 10 s |
| daemon | tarefa de espanhol: ≥ 80% certo | `proud` por 60 s |
| daemon | tarefa de espanhol: 50% a 80% | `happy` 0,6 por 30 s |
| daemon | tarefa de espanhol: < 50% | `worried` 0,5 por 30 s (nunca triste nem brava) |
| daemon | conta vencendo em até 1 dia / depois | `worried` 0,8 por 60 s / 0,4 por 30 s |
| daemon | risco de mofo | `worried` 0,6 por 60 s |
| daemon | sugestão de pausa | `worried` 0,4 por 20 s |

### Garantias

- **Ao conectar**, o ESP32 recebe o último `state` e o último `mood` retidos.
- **Last Will:** se o laço de voz cai ou perde a rede, o broker publica
  `{"state": "offline"}` retido sozinho. Ao sair limpo, o laço publica o mesmo.
  O daemon publica só humor e não tem Last Will: se ele cair, o rosto continua.
- **Humor tem dois publicadores** (voz e daemon): vale o último que chegar.
- **`level` só manda o último valor.** Se a rede atrasa, os intermediários são
  descartados; volume repetido não é reenviado. Ao sair de `speaking`, chega
  `"0"`.
- O `level` chega adiantado pela latência de saída do áudio (tipicamente
  dezenas de ms). Suavizar no ESP32 (por exemplo, média exponencial) esconde
  isso e o tremor do volume.

## Firmware

No repositório do corpo, [Rémige](https://github.com/Tonny-Francis/remige/tree/main/firmware/face): PlatformIO, LovyanGFX e PubSubClient no
ESP32-S3, e um simulador no Mac com o mesmo código de desenho (janela SDL ouvindo
o MQTT). Sem `level` por 300 ms, a boca fecha; sem Wi-Fi ou broker, o rosto dorme.

O laço de voz usa keepalive de 10 s: se a rede cair sem fechar a conexão, o broker
dispara o Last Will em ~15 s.

## Cabeça (Rémige)

No corpo, o mesmo firmware desenha um olho grande em cada tela redonda e move a
cabeça. A pose sai do estado, do humor e do olhar, no próprio ESP32, como os olhos;
a Valentina só pede gestos e, quando souber onde a pessoa está, um ponto para olhar.

| Junta | Servo | Vem de |
|---|---|---|
| pescoço (inclinar para a frente) | STS3215 | inclina para quem fala ao ouvir; cai ao dormir |
| acenar (olhar para cima/baixo) | STS3215 | o olhar vertical; acenos pequenos no ritmo da voz |
| girar | STS3215 | o olhar horizontal (o olhar à toa vira cabeça olhando em volta) |
| inclinar de lado | SCS0009 | curiosa inclina, preocupada e triste inclinam para o outro lado |
| antenas | 2 × SCS0009 | feliz e surpresa em pé, triste e com sono caídas, curiosa uma só |

| `gesture` | Movimento | A Valentina usa quando |
|---|---|---|
| `nod` | acena que sim (~1,2 s) | cumprimenta ao começar e na despedida |
| `shake` | balança que não | o turno falhou |
| `tilt` | inclina de lado e volta | ouviu outra voz na sala |

`look`: `yaw` + = para a direita dela, `pitch` + = para cima, em graus (até ±30 e
±20); depois de `seconds` (padrão 3, até 30), a cabeça volta ao olhar do estado.
Gesto ou campo desconhecido é ignorado.

O código da cabeça fica no repositório do corpo,
[Rémige](https://github.com/Tonny-Francis/remige/tree/main/firmware/face).

