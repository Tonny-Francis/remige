# Refino na GPU

O andar é treinado no Mac por dias (`sim/treino/andar_treinar.py`). A GPU entra para
refinar: começa da política do Mac e usa as horas pagas para muitos mais robôs em paralelo.

```
andar_mjx.py        o ambiente do andar em MJX/JAX: mesma observação, ação e recompensa do Mac
treinar_gpu.py      PPO do Brax, começando de pesos_iniciais.npz; para sozinho no tempo dado
adaptar_pesos.py    gera pesos_iniciais.npz da última política (rode no Mac antes)
preparar_pesos.py   o mesmo, a partir do treino antigo do Mac (stable-baselines3, v1)
painel/             página no Mac com 16 robôs e os números do treino
preparar_ec2.sh     prepara a EC2, roda o refino e desliga a máquina
saida/              resultado: politica_gpu.npz, progresso.csv, log.txt (fora do git)
```

Rodou numa g6e.xlarge em 29/11/2026: ~210 mil passos por segundo depois de compilar, 213
milhões de passos em 40 min. `painel/painel.py` mostra o treino numa página no Mac.

## Orçamento: US$ 10 por mês

Teto combinado em 29/11/2026 para a máquina de treino. Preços aproximados em us-east-1;
a fatura da AWS é a que vale.

| Item | Custo | O que fazer |
|---|---|---|
| g6e.xlarge ligada | ~US$ 1,86 por hora | uma rodada de 40 min sai ~US$ 1,25 |
| Disco de 100 GB com a máquina parada | ~US$ 8 por mês | **apagar a instância** depois de copiar `gpu/saida` |
| Preparo a cada rodada nova | ~7 min (~US$ 0,22) | já está no custo da rodada |

Apagando a instância entre as rodadas, cabem cerca de **5 horas de GPU por mês**, ou umas
7 rodadas de 40 minutos. Guardando o disco, sobra pouco mais de 1 hora.

## Próxima sessão: rodada 2, 1 hora de treino

Estado em 29/11/2026: pesos, ambiente e prova prontos. Custo estimado: ~US$ 2,40
(g6e.xlarge ~1 h 15 min). Gasto em novembro: ~US$ 2,20 dos US$ 10.

1. **No Mac:** enviar os commits (`git push`); a máquina baixa o repositório do GitHub.
2. **AWS:** criar a instância (conta do console, us-east-1): imagem
   `ami-0ba1ac2e319bff082` ou a "Deep Learning Base OSS Nvidia Driver, Ubuntu 24.04" mais
   nova, g6e.xlarge, chave `remige`, grupo `remige-ssh` (atualizar o IP de SSH se mudou),
   disco gp3 de 100 GB apagado junto com a instância, *shutdown behavior* **stop**. Como
   *user data*, para o treino começar sozinho:

   ```bash
   #!/bin/bash
   sudo -u ubuntu -H bash -c 'cd ~ && curl -fsSL https://raw.githubusercontent.com/Tonny-Francis/remige/main/gpu/preparar_ec2.sh -o preparar.sh && bash preparar.sh 60 80 > rodada.log 2>&1'
   ```

3. **No Mac:** pôr `ubuntu@IP` em `gpu/painel/host.txt` e abrir o painel:

   ```bash
   uv run --no-project --with numpy --with mujoco python gpu/painel/painel.py
   ```

4. **Fim:** copiar `~/remige/gpu/saida` da máquina, conferir, rodar a prova, e **apagar a
   instância** (disco junto).

   ```bash
   scp -i ~/Downloads/remige.pem -r ubuntu@IP:remige/gpu/saida ./gpu/saida/rodada4
   ```

   ```bash
   uv run --no-project --with mujoco --with gymnasium --with stable-baselines3 python -I sim/prova.py gpu/saida/rodada4/saida/politica_gpu.npz --nome rodada2
   ```

5. Para a rodada seguinte, os pesos iniciais saem dessa política:

   ```bash
   uv run --no-project --with numpy python gpu/adaptar_pesos.py gpu/saida/rodada4/saida/politica_gpu.npz TOTAL_DE_PASSOS
   ```

O que olhar na rodada 2: quedas com atraso (era 100%), inclinação média (era 10°) e o
robô parado sem marchar (eram 2,3 passos por segundo). Com a recompensa nova, ele pode
piorar nas primeiras medições antes de melhorar.
