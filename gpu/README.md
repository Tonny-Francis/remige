# Refino na GPU

O andar é treinado no Mac por dias (`sim/treino/andar_treinar.py`). A GPU entra para
refinar: começa da política do Mac e usa as horas pagas para muitos mais robôs em paralelo.

```
andar_mjx.py        o ambiente do andar em MJX/JAX: mesma observação, ação e recompensa do Mac
treinar_gpu.py      PPO do Brax, começando de pesos_iniciais.npz; para sozinho no tempo dado
preparar_pesos.py   converte a política do Mac em pesos_iniciais.npz (rode no Mac antes)
preparar_ec2.sh     prepara a EC2, roda o refino e desliga a máquina
saida/              resultado: politica_gpu.npz, progresso.csv, log.txt (fora do git)
```

Testado no Mac em CPU (`python gpu/treinar_gpu.py --teste`): a conversão dos pesos é exata
nos dois sentidos, e a cadeia inteira roda, salva e para. Ainda não rodou numa GPU.

## Passo a passo (1 hora de EC2)

**No Mac, antes de ligar a máquina:**

1. Gere os pesos com a política mais recente do Mac, faça o commit e o push. A EC2 baixa o
   repositório do GitHub.

   ```bash
   uv run --no-project --with mujoco --with gymnasium --with stable-baselines3 python -I gpu/preparar_pesos.py
   ```

**Na AWS, ao criar a instância:**

2. AMI **Deep Learning Base OSS Nvidia Driver GPU AMI (Ubuntu 24.04)**, tipo `g6e.xlarge` (ou
   `g6.xlarge`), disco root de 100 GB gp3, SSH só do seu IP, chave `remige`. Em *Advanced
   details*, deixe *Shutdown behavior* como **Stop**.

**Na máquina (usuário `ubuntu`):**

3. Entre por SSH e rode o preparo em segundo plano (continua mesmo se a conexão cair):

   ```bash
   ssh -i remige.pem ubuntu@IP_DA_MAQUINA
   ```

   ```bash
   curl -fsSL https://raw.githubusercontent.com/Tonny-Francis/remige/main/gpu/preparar_ec2.sh -o preparar.sh && nohup bash preparar.sh 30 55 > rodada.log 2>&1 &
   ```

   ```bash
   tail -f rodada.log
   ```

   `30` são os minutos de treino; `55` é o limite: a máquina desliga sozinha nesse tempo,
   aconteça o que acontecer. Ao terminar o treino, ela desliga 10 minutos depois.

**De volta no Mac:**

4. Traga o resultado e veja o Rémige andando com a política da GPU:

   ```bash
   scp -i remige.pem -r ubuntu@IP_DA_MAQUINA:~/remige/gpu/saida ./gpu/
   ```

   ```bash
   uv run --no-project --with mujoco --with gymnasium --with stable-baselines3 mjpython -I sim/treino/andar_treinar.py ver gpu/saida/politica_gpu.npz
   ```

5. Confira na AWS se a instância ficou **stopped**. Parada, ela cobra só o disco (~US$ 8/mês
   por 100 GB) e o IP público, se houver um Elastic IP guardado.

## O que esperar da primeira hora

- ~10 min de preparo (instalar e compilar o JAX na primeira vez).
- ~30 min de treino. O `log.txt` mostra a cada avaliação a recompensa, quanto dura o
  episódio e a velocidade pedida contra a feita; o `progresso.csv` guarda o mesmo.
- O número que importa desta rodada é a **velocidade do treino na GPU** (passos por
  segundo). Com ele dá para planejar as próximas rodadas e o custo de verdade.
