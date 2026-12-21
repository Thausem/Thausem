# Colocando o Thausem Editor no ar

O editor é um app web: o servidor guarda os vídeos, analisa e exporta com
FFmpeg, e a interface roda no navegador (computador ou celular, e pode ser
instalada como app). O caminho recomendado é **Docker + Caddy**: HTTPS
automático, senha e tudo num comando.

## 1. Servidor

| | Mínimo | Recomendado |
|---|---|---|
| CPU | 2 vCPU | 4–8 vCPU (ou GPU NVIDIA para exportar com NVENC) |
| RAM | 2 GB | 8 GB (legendas com o modelo `small` usam ~1 GB) |
| Disco | 40 GB | 200 GB+ |
| Sistema | Linux com Docker 24+ e Compose v2 | Ubuntu 24.04 |

Uma partida gravada ocupa bastante espaço (1 h em 1080p60 tem de 10 a 20 GB),
e cada projeto guarda o original, um vídeo leve para a prévia (540p) e as
exportações. Use `THAUSEM_PROJECT_TTL_DAYS` para apagar projetos parados.

## 2. Subir com Docker (HTTPS automático)

1. Aponte o domínio para o servidor: um registro DNS **A** (e **AAAA**, se
   tiver IPv6), por exemplo `editor.seudominio.com`. Libere as portas 80 e 443.
2. No servidor:

```bash
git clone <este repositório> thausem && cd thausem
cp .env.example .env
nano .env        # THAUSEM_PASSWORD (senha forte) e THAUSEM_DOMAIN=editor.seudominio.com
docker compose up -d --build
```

3. Abra `https://editor.seudominio.com` e entre com a senha.

O Caddy pega e renova o certificado sozinho. Para testar no próprio PC, deixe
`THAUSEM_DOMAIN=localhost` e abra `https://localhost`. O navegador vai avisar
do certificado local.

**Atualizar:** `git pull && docker compose up -d --build`. Os projetos ficam no
volume `thausem-data` e não se perdem.

**Ver os logs:** `docker compose logs -f thausem`.

## 3. Placa de vídeo (opcional)

- **NVIDIA (NVENC):**
  1. Instale o driver e o
     [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html).
  2. Suba com o arquivo extra:

     ```bash
     docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build
     ```

  Com `THAUSEM_ENCODER=auto`, o editor testa o NVENC e usa se funcionar. As
  legendas também usam a GPU (`THAUSEM_WHISPER_DEVICE=auto`), e aí dá para usar
  `THAUSEM_WHISPER_MODEL=medium` ou `large-v3`.
- **Intel (Quick Sync):** adicione ao serviço `thausem` no compose:

  ```yaml
  devices:
    - /dev/dri:/dev/dri
  ```

O FFmpeg da imagem já vem com `h264_nvenc` e `h264_qsv`.

## 4. Variáveis importantes

Todas estão em [`.env.example`](../.env.example) e na tabela do
[README](../README.md#configuração). Na internet, sempre:

- `THAUSEM_PASSWORD`: senha forte. Sem ela, qualquer pessoa com o endereço usa
  o editor.
- `THAUSEM_TRUST_PROXY=1`: atrás do Caddy ou do nginx. O editor passa a ler o
  IP real (para o limite de tentativas de login) e o HTTPS (para o cookie
  seguro) do proxy.
- **Nunca** ligue `THAUSEM_ALLOW_LOCAL_PATHS` num servidor. Isso deixa abrir
  qualquer arquivo de vídeo do disco pelo caminho, o que só faz sentido no
  próprio PC.

## 5. Legendas automáticas

A imagem já vem com o `faster-whisper`. O modelo de fala é baixado no
primeiro uso e fica no volume `whisper-models`. Para já embutir o modelo na
imagem, por exemplo num servidor sem internet:

```bash
docker compose build --build-arg PRELOAD_WHISPER=small
```

Para uma imagem menor, sem legendas (cerca de 300 MB a menos):

```bash
docker compose build --build-arg WITH_CAPTIONS=0
```

O padrão é o modelo `small`, o mínimo recomendado para português. As
legendas em PT-BR vêm marcadas ao criar cada projeto.

### Comandos e pedido inicial

A barra de comandos e o pedido inicial funcionam sem configurar nada: o próprio
servidor entende os pedidos em português.

**Claude (pedidos livres):** a imagem já vem pronta. Conecte pelo editor, no
botão **Conectar o Claude**, colando uma chave de API, ou defina a chave no
`.env` e suba de novo com `docker compose up -d`:

```bash
# .env
ANTHROPIC_API_KEY=sk-ant-...
```

Todos que entram no editor usam a mesma conta, e o uso é cobrado nela. Uma chave
colada pela tela fica em `claude.json`, no volume de dados, com acesso só para o
usuário do servidor (e entra no backup). `THAUSEM_AI=off` desliga o Claude.

Só o texto do comando e um resumo do projeto vão para a Anthropic, nunca o
vídeo.

## 6. Backup

```bash
# salva todos os projetos num arquivo
docker run --rm -v thausem_thausem-data:/data -v "$PWD":/backup ubuntu \
  tar czf /backup/thausem-backup.tgz -C / data
# restaura
docker run --rm -v thausem_thausem-data:/data -v "$PWD":/backup ubuntu \
  tar xzf /backup/thausem-backup.tgz -C /
```

O nome do volume começa com o nome da pasta do projeto. Confira com
`docker volume ls`.

## 7. Usando nginx em vez do Caddy

Use o modelo em [`deploy/nginx.conf`](../deploy/nginx.conf), que já desliga o
buffer de upload e aumenta os tempos limite. Gere o certificado com
`certbot --nginx -d editor.seudominio.com` e rode o editor só na máquina local:

```bash
docker build -t thausem-editor:latest .
docker run -d --name thausem --restart unless-stopped -p 127.0.0.1:8765:8765 \
  --env-file .env -v thausem-data:/data -v whisper-models:/opt/whisper thausem-editor:latest
```

## 8. Sem Docker (systemd)

```bash
sudo apt install ffmpeg python3-venv git
sudo useradd --system --create-home thausem
sudo mkdir -p /opt/thausem /var/lib/thausem && sudo chown thausem: /opt/thausem /var/lib/thausem
sudo -u thausem git clone <este repositório> /opt/thausem/app
sudo -u thausem python3 -m venv /opt/thausem/venv
sudo -u thausem /opt/thausem/venv/bin/pip install -r /opt/thausem/app/requirements.txt \
  -r /opt/thausem/app/requirements-captions.txt
sudo -u thausem cp /opt/thausem/app/.env.example /opt/thausem/app/.env   # e edite a senha
```

`/etc/systemd/system/thausem.service`:

```ini
[Unit]
Description=Thausem Editor
After=network.target

[Service]
User=thausem
WorkingDirectory=/opt/thausem/app
EnvironmentFile=/opt/thausem/app/.env
Environment=THAUSEM_WORKSPACE=/var/lib/thausem
ExecStart=/opt/thausem/venv/bin/python run.py --host 127.0.0.1 --port 8765 --no-browser
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

Depois, `sudo systemctl enable --now thausem` e um proxy com HTTPS na frente
(Caddy ou nginx).

## 9. Segurança e limites

- **Login:** 10 tentativas erradas em 5 minutos bloqueiam o IP por alguns
  minutos.
- **Sessão:** o cookie da sessão é HttpOnly, SameSite e Secure no HTTPS. Ele
  deriva da senha, então trocar a senha desconecta todo mundo.
- **Envio do vídeo:** vai em partes de 8 MB e continua de onde parou se a
  conexão cair. Depois de fechar o navegador, é só escolher o mesmo arquivo de
  novo. Envios não terminados são apagados depois de 48 h. O limite total é `THAUSEM_MAX_UPLOAD_GB`. Música (até 300 MB)
  e LUT sobem inteiras, por isso o proxy aceita corpos de até 320 MB.
- **Fila:** análises e exportações rodam em fila (`THAUSEM_ANALYSIS_WORKERS`,
  `THAUSEM_RENDER_WORKERS`). Se o servidor reiniciar no meio de uma análise, ela
  volta para a fila sozinha.
- **Uso pensado:** o editor é para uma pessoa ou um time pequeno, com uma
  senha compartilhada. Ele não tem contas separadas por usuário.
