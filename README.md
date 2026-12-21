# Thausem Editor

Editor de vídeo **web** para gameplay, com **pré-edição automática** em três
modos e tudo corrigível à mão. Roda num servidor (Docker, com HTTPS e senha)
ou no próprio PC, e abre no navegador.

| Modo | O que prioriza | Formatos do vídeo longo (padrão de sucesso) |
|---|---|---|
| **Livre** | qualquer vídeo: volume, transientes, movimento, trocas de cena | Melhores momentos 5–12 min · Montagem 1–3 min · Resumo 15–25 min |
| **League of Legends** | teamfights e abates (banner de anúncio, kill feed), contexto antes da luta, corta a tela cinza da morte | **Highlights 8–12 min** · Montagem 3–8 min · Partida resumida 15–25 min |
| **Counter-Strike 2** | seus abates (borda vermelha no kill feed), 2K/3K/4K/ACE por round, tiros e flicks | **Frag movie 1–3 min** · Highlights 6–12 min · Partida resumida 15–25 min |

Os cortes verticais (9:16, 1080×1920) saem na faixa de duração que funciona
para cada jogo em cada plataforma:

| Corte | Livre | LoL | CS2 |
|---|---|---|---|
| TikTok | 15–34 s | 20–45 s | 15–35 s |
| Instagram Reels | 12–30 s | 15–35 s | 12–30 s |
| YouTube Shorts | 20–50 s | 20–55 s | 15–45 s |
| TikTok 1 min+ (Recompensas, opcional) | 61–90 s | 61–90 s | 61–90 s |

A pesquisa por trás desses números e de cada decisão está em
[`docs/ANALISE.md`](docs/ANALISE.md). Como colocar no ar está em
[`docs/DEPLOY.md`](docs/DEPLOY.md).

## O que a pré-edição faz

Você envia a gameplay, escolhe o modo, o formato e a duração final. O editor:

1. **Analisa** imagem e áudio na CPU (FFmpeg + NumPy): volume, transientes,
   movimento, trocas de cena, brilho e saturação, e as áreas do HUD em
   resolução maior.
   - **CS2:** cada entrada nova no kill feed é um abate, e a borda vermelha diz
     que o abate é seu. Os abates viram rounds (no máximo 5 por round).
   - **LoL:** banner de anúncio (Double Kill, Ace...) e kill feed. A tela cinza
     da morte é marcada e fica fora do corte.
2. **Corta** os melhores lances até a duração pedida (±0,1 s):
   - o vídeo longo abre com o melhor lance (gancho), e a montagem e o frag
     movie crescem até o melhor lance no final;
   - entre abates perto, o trecho é acelerado; entre abates longe, há corte
     seco;
   - as bordas não ficam em tempo morto e o corte cai no vale do áudio.
3. **Efeitos nos melhores lances:** câmera lenta com rampa suave e zoom de
   impacto, com whoosh e impacto sintetizados.
4. **Corrige a cor:** níveis, gama, contraste e saturação medidos no vídeo,
   depois o look do modo (LoL mais saturado, CS2 com mais contraste e
   nitidez). HDR é convertido para BT.709. Dá para usar LUT `.cube`.
5. **Trata o áudio:**
   - **jogo:** passa-alta e compressor;
   - **voz** (faixa do microfone do OBS): redução de ruído, de-esser, presença
     e compressor;
   - **faixas:** detecta microfone gravado num canal só e faixa duplicada.
   - **música:** opcional, com BPM, *drop*, cortes na batida e ducking;
   - **final:** -14 LUFS com pico verdadeiro ≤ -1 dBTP, medido no arquivo.
6. **Monta os cortes verticais:**
   - enquadramento recortado, inteiro com fundo desfocado, ou facecam em cima;
   - gancho escrito nos primeiros 2,5 s e legenda palavra a palavra;
   - contador 2K/3K/ACE e kill feed visível no CS2;
   - área segura de cada app respeitada e final seco para o loop.
7. **Prepara a publicação:**
   - títulos e descrição;
   - capítulos válidos para o YouTube;
   - hashtags (3 acima do título, nunca mais de 15);
   - thumbnails 1280×720 e legendas `.srt`.

Tudo pode ser **corrigido à mão**:
- **clipes:** arrastar as bordas, reordenar, dividir, ligar e desligar;
- **efeitos:** velocidade, rampa e zoom;
- **cor e áudio:** com prévia ao vivo;
- **cortes verticais:** texto e enquadramento de cada um;
- **legendas:** editar as palavras.

Desfazer/refazer vale para tudo, inclusive para "Pré-editar" de novo.

## Rodar

### No servidor (recomendado: Docker + HTTPS)

```bash
cp .env.example .env        # defina THAUSEM_PASSWORD e THAUSEM_DOMAIN
docker compose up -d --build
```

Abra `https://SEU_DOMINIO`. O Caddy pega o certificado sozinho. Detalhes,
GPU NVIDIA, nginx e backup em [`docs/DEPLOY.md`](docs/DEPLOY.md).

### No próprio PC (o jeito mais simples)

1. Baixe o ZIP do editor no GitHub (**Code → Download ZIP**) e extraia.
2. Clique duas vezes no arquivo de início:
   - **Windows:** `Iniciar-Thausem.bat`
   - **macOS:** `Iniciar-Thausem.command` (se o Mac bloquear, clique com o
     botão direito → **Abrir**)
   - **Linux:** `bash iniciar.sh`
3. O editor abre sozinho no navegador, em `http://127.0.0.1:8765`. Deixe a
   janela preta aberta enquanto usa o editor; fechar a janela fecha o editor.

Na primeira vez ele prepara tudo sozinho, o que leva alguns minutos:
- **Python:** no Windows, instala se faltar. Nesse caso, feche a janela e
  clique de novo no arquivo de início.
- **Bibliotecas:** instala o que o editor usa.
- **FFmpeg:** no Windows, baixa sozinho para a pasta `tools/`. No Mac, instala
  pelo Homebrew.

Nas próximas vezes, o editor abre em segundos.

Se algo der errado, o erro aparece na janela e fica guardado em
`workspace/thausem.log`.

Pelo terminal, o mesmo é:

```bash
pip install -r requirements.txt
pip install -r requirements-captions.txt   # opcional: legendas automáticas
python run.py
```

Os projetos ficam em `./workspace` (mude com `THAUSEM_WORKSPACE`).

## Uso

1. **Novo projeto:**
   - arraste o vídeo (o envio é em partes e continua de onde parou se a
     conexão cair);
   - escolha o modo, o formato (a duração ideal já vem preenchida) e quantos
     cortes por plataforma você quer;
   - em **O que você espera do vídeo?**, escreva o pedido do seu jeito (veja
     [Pedido inicial](#pedido-inicial)). Os campos do formulário já mudam
     conforme o que foi entendido;
   - deixe marcado **Legendas automáticas em português (PT-BR)**: a fala é
     transcrita logo depois da análise.
2. **Revise na timeline:**
   - **o que aparece:** miniaturas, forma de onda, curva de intensidade, abates
     (os seus em vermelho) e tempo morto sombreado;
   - **os clipes:** azul = destaque, roxo = gancho, vermelho = câmera lenta/zoom;
   - **comparar a cor:** segure **C** para ver antes e depois;
   - **quadro exato:** **E** mostra o quadro como vai sair no render.
3. **Cortes:**
   - selecione um corte vertical na lista e a prévia vira 9:16;
   - a timeline passa a mostrar só aquele corte.
4. **Pré-editar:** refaz tudo com outro modo ou outra duração. Música, faixas e
   marcadores (**M**) são mantidos, e os marcadores entram sempre no corte.
5. **Comandos:** escreva o que quer mudar na barra embaixo do vídeo (veja
   [Comandos](#comandos)).
6. **Legendas:** as automáticas acompanham cada corte e comando; dá para
   corrigir o texto à mão (veja [Legendas em PT-BR](#legendas-em-pt-br)).
7. **Publicar:** títulos, descrição com capítulos, hashtags e thumbnails.
8. **Exportar:** fila de exportação com progresso e cancelamento. Cada arquivo
   mostra o loudness e o pico medidos.

### Ferramentas de edição

Depois da pré-edição, tudo pode ser ajustado à mão, no vídeo principal e em
cada corte vertical (cada um tem os próprios textos e efeitos):

| Ferramenta | Onde | O que faz |
|---|---|---|
| **Dividir, duplicar, apagar, reordenar** | barra de ferramentas e lista de clipes | corta no cursor (**S**), arrasta as bordas e o meio dos clipes na timeline, liga/desliga (**D**) |
| **Velocidade e rampa** | painel do clipe | 0,1–8×, com rampa suave de entrada e saída (câmera lenta no abate) |
| **Zoom com ponto de foco** | painel do clipe → "Ponto do zoom" | clique na prévia onde o zoom deve aproximar (a mira, o kill feed); "Tempo do zoom" faz um empurrão suave |
| **Congelar quadro** | **F** ou ❄ Congelar | para a imagem no cursor por 0,1–10 s, com zoom lento opcional; o som do jogo pausa e a música continua |
| **Transições** | painel do clipe | corte seco, escurecer, flash branco ou dissolver, com duração ajustável e "Transição em todos" |
| **Volume por clipe** | painel do clipe | 0–200% ou mudo, com rampa curta para não estalar |
| **Textos** | aba **Texto** ou **T** | modelos prontos (título, hype, legenda inferior, chamada), contorno/caixa/sombra, cor, tamanho, entrada pop/fade/deslizar; arraste o texto na prévia (gruda no centro) e a duração na faixa da sequência |
| **Efeitos sonoros** | barra de ferramentas ou aba **Áudio** | whoosh, impacto, subida, pop e ding no cursor; o som "bate" no ponto marcado; arraste na faixa da sequência |
| **Logo / marca d'água** | aba **Texto** | PNG com transparência, canto, tamanho e opacidade; nos verticais fica fora da área dos botões do app |
| **Cor** | aba **Cor** | exposição, contraste, saturação, temperatura, nitidez, LUT, predefinições, comparação **C** |
| **Áudio** | aba **Áudio** | música com ducking, faixas extras, efeitos automáticos, -14 LUFS e pico ≤ -1 dBTP na exportação |
| **Legendas** | aba **Legendas** | fala transcrita, palavra por palavra, editável; acompanha as edições |
| **Comandos** | barra embaixo do vídeo (**/**) | pedidos em português: "mais contraste", "câmera lenta nos abates", "tira os primeiros 10 segundos" |

A **faixa da sequência** (acima da timeline) mostra o vídeo como vai sair:
clipes, textos e efeitos no tempo final. Clique para ir ao ponto, arraste os
textos e efeitos para mudar o tempo.

### Pedido inicial

Antes de enviar o vídeo, em qualquer modo (Livre, LoL ou CS2), escreva o que
você espera, como falaria com um editor. Enquanto você escreve, aparece a lista
do que o editor vai seguir, e os campos de duração, cortes e legendas mudam
junto (com destaque). Clique nos exemplos para juntar ao pedido.

| Modo | Exemplo de pedido |
|---|---|
| LoL | "vídeo de 8 minutos só com as teamfights, guarda o melhor pro final, legenda em português e 2 cortes por plataforma" |
| CS2 | "frag movie de 2 minutos só com os aces e 4Ks, câmera lenta nos abates e flash entre os cortes" |
| Livre | "vídeo de 5 minutos com os melhores momentos, tira as partes paradas e começa com o melhor momento" |

O que o pedido controla:
- **na escolha dos lances:** duração, formato, só lances grandes (teamfights,
  pentakill; 2K, 3K, 4K, ACE), ordem (cronológica ou "o melhor no final"),
  abertura com o melhor lance, ritmo ("direto ao ponto", "com mais contexto"),
  com ou sem câmera lenta automática;
- **nos cortes verticais:** quantos, de quantos segundos, só para algumas
  plataformas ("só para TikTok e Reels"), compilado de 1 min+ do TikTok;
- **depois da pré-edição:** qualquer [comando](#comandos) ("mais contraste",
  "estilo trailer", "legenda em português", "exporta em 1080p").

O editor diz com honestidade o que não detecta sozinho: Barão, dragão e torres
no LoL; clutch, headshot e bomba no CS2. Para esses, marque o momento com **M**
e refaça a pré-edição.

Ao abrir o projeto, o resultado do pedido aparece embaixo do vídeo. Na aba
**Cortes**, a caixa **Seu pedido** deixa mudar o texto e **Refazer a
pré-edição com este pedido**. O botão **⚡ Pré-editar** do topo também segue o
pedido salvo.

### Comandos

Na barra embaixo do vídeo (atalho **/**), escreva o que quer mudar, em
português, do jeito que falaria. Dá para pedir várias coisas de uma vez
("mais contraste e flash entre os cortes"). O pedido vale para o vídeo aberto
(principal ou corte vertical), a não ser que você diga outro ("no TikTok", "nos
cortes", "em tudo"). **Ctrl+Z** desfaz o comando inteiro, e ↑/↓ trazem os
comandos anteriores.

| Pedido | Exemplos |
|---|---|
| Problemas | "tá escuro", "tá estourado", "a cor tá apagada", "a voz tá baixa", "a música tá abafando a voz", "o som tá estourando", "o final ficou seco", "não dá pra ver o abate" |
| Ritmo | "o meio tá arrastado", "demora pra começar", "tira as partes paradas", "tá muito corrido" |
| Estilos | "estilo trailer", "deixa mais dinâmico", "sem firula", "deixa profissional", "pra viralizar", "estilo retrô", "clima sombrio", "estilo meme" |
| Duração | "deixa com 8 minutos", "mais curto", "deixa o reels com 25 segundos" |
| Cor | "mais contraste", "menos saturação", "mais quente", "preto e branco", "cara de cinema" |
| Som | "música mais baixa", "aumenta a voz", "deixa a música 30%", "melhora a voz" |
| Cortes | "tira os primeiros 10 segundos", "corta de 1:20 até 1:35", "apaga o segundo clipe", "divide aqui" |
| Efeitos | "câmera lenta nos abates", "slow nas 3 melhores jogadas", "acelera esse trecho 1.5x", "congela por 2 segundos", "zoom no abate" |
| Transições | "flash entre os cortes", "escurece o final", "dissolve no começo" |
| Texto e efeitos | `coloca o texto "QUE JOGADA" no 0:45`, "whoosh nos cortes", "impacto nos abates", "gancho: ACE NO ÚLTIMO ROUND" |
| Verticais | "fundo desfocado", "facecam em cima no TikTok", "refaz os cortes com 4 por plataforma" |
| Legendas | "legenda em português", "legenda em inglês nos cortes", "grava a legenda no vídeo", "tira a legenda" |
| Outros | "logo no canto superior direito", "exporta em 1080p 60 fps", "exporta tudo", "desfaz", "modo LoL" |

**Tudo isso funciona sem IA e sem internet:** o próprio editor entende os
pedidos, inclusive:
- **reclamações:** "tá escuro" clareia, "a voz tá baixa" sobe a voz e abaixa a
  música quando você fala;
- **estilos:** cada um é um conjunto de ajustes (o trailer, por exemplo, usa
  cor impactante, escurecer entre os cortes, câmera lenta nos 3 melhores
  lances e um final que escurece), desfeito de uma vez com Ctrl+Z;
- **ritmo:** "o meio tá arrastado" tira o tempo parado antes e depois de cada
  lance só no meio do vídeo, sempre deixando o abate com respiro;
- **escrita informal:** abreviações ("vc", "mt", "pfv"), letras repetidas
  ("maaais") e erros de digitação ("contrate", "legeda", "musca"). O editor
  avisa como entendeu: "Entendi “contrate” como “contraste”".

Quando algo não é entendido, aparecem sugestões parecidas para clicar.

**Extra opcional (desligado):** dá para mandar ao Claude o que o editor não
entender. Isso só acontece com `THAUSEM_AI=on`, o pacote de
`requirements-ai.txt` instalado e uma credencial da Anthropic (`ant auth login`
ou `ANTHROPIC_API_KEY`). Vai só o pedido e um resumo do projeto, nunca o
vídeo.

### Legendas em PT-BR

- **Automáticas:** marcadas na criação do projeto (ou ligadas na aba
  **Legendas**, ou com o comando "legenda em português"). A fala é transcrita
  com o modelo **small** do Whisper e o vocabulário do jogo (abates, armas,
  objetivos), para acertar termos como "clutch", "Barão" e "AWP".
- **Acompanham a edição:** ao cortar, mudar a velocidade, refazer a
  pré-edição ou dar um comando, as legendas se reajustam sozinhas. Só o
  trecho novo é transcrito, porque o resultado fica guardado por idioma.
- **Correção à mão:** edite o texto na aba **Legendas** (vídeo principal) ou
  **Verticais** (cada corte). A legenda corrigida passa a ser sua e deixa de
  ser refeita, e **Voltar ao automático** desfaz isso.
- **Onde saem:** nos verticais, gravadas no vídeo em blocos curtos de até 3
  palavras; no vídeo principal, como arquivo `.srt` para enviar ao YouTube
  (dá para gravar no vídeo também).

### Atalhos

| Tecla | Ação |
|---|---|
| Espaço | tocar / pausar |
| ← / → | 1 quadro (Shift: 1 s) |
| Home | início |
| J / L | clipe anterior / próximo |
| S | dividir o clipe no cursor |
| F | congelar o quadro do cursor |
| T | novo texto no cursor |
| M | marcador (o momento entra sempre na pré-edição) |
| E | quadro exato do render |
| / | barra de comandos |
| C (segurar) | comparar com a cor original |
| D | ligar/desligar o clipe selecionado |
| Delete | remover o clipe, texto ou efeito selecionado |
| Esc | cancelar a escolha do ponto do zoom |
| Ctrl+Z / Ctrl+Shift+Z (ou Ctrl+Y) | desfazer / refazer |
| Roda do mouse na timeline | zoom (Shift: rolar) |
| Duplo clique na timeline | novo clipe (no ruler: apaga o marcador) |

## Configuração

Tudo por variáveis de ambiente (veja [`.env.example`](.env.example)):

| Variável | Padrão | O que faz |
|---|---|---|
| `THAUSEM_PASSWORD` | vazio | senha de acesso (**obrigatória na internet**); vazio = sem login |
| `THAUSEM_WORKSPACE` | `./workspace` (`/data` no Docker) | onde ficam projetos, envios e cache |
| `THAUSEM_TRUST_PROXY` | `0` | `1` atrás do Caddy/nginx (IP e HTTPS vêm do proxy) |
| `THAUSEM_MAX_UPLOAD_GB` | `20` | tamanho máximo de um vídeo |
| `THAUSEM_PROJECT_TTL_DAYS` | `0` | apaga projetos parados há mais de N dias (0 = nunca) |
| `THAUSEM_ENCODER` | `auto` | `auto` testa NVENC/QSV/VideoToolbox; ou `libx264`, `h264_nvenc`... |
| `THAUSEM_RENDER_WORKERS` | `1` | exportações ao mesmo tempo |
| `THAUSEM_ANALYSIS_WORKERS` | `1` | análises ao mesmo tempo |
| `THAUSEM_WHISPER_MODEL` | `small` | modelo das legendas: `tiny`, `base`, `small`, `medium`, `large-v3` (para português, `small` ou maior) |
| `THAUSEM_WHISPER_DEVICE` | `auto` | `cpu`, `cuda` ou `auto` |
| `THAUSEM_WHISPER_DIR` | `cache/whisper` | onde os modelos de fala ficam guardados |
| `THAUSEM_PROXY_HEIGHT` | `540` | altura do vídeo leve usado na prévia |
| `THAUSEM_ALWAYS_PROXY` | `1` | sempre gera o vídeo leve da prévia (recomendado na web) |
| `THAUSEM_ALLOW_LOCAL_PATHS` | `0` | `1` permite abrir arquivo pelo caminho no servidor (**só uso local**) |
| `THAUSEM_HOST` / `THAUSEM_PORT` | `127.0.0.1` / `8765` | onde o `run.py` escuta |
| `THAUSEM_HWACCEL` | vazio | decodificação por placa de vídeo na análise (`auto`, `cuda`, `d3d11va`...); vazio = CPU, o mais seguro |
| `THAUSEM_FFMPEG` / `THAUSEM_FFPROBE` | PATH | caminho de um FFmpeg específico |
| `THAUSEM_AI` | `off` | `on` liga o extra opcional do Claude (precisa de `requirements-ai.txt` e credencial) |
| `ANTHROPIC_API_KEY` | vazio | credencial do extra opcional (no PC, `ant auth login` também serve) |
| `THAUSEM_AI_MODEL` / `THAUSEM_AI_EFFORT` | Claude Opus (veja `thausem/ai.py`) / `low` | modelo e esforço do extra opcional |

## Estrutura

```
run.py                  inicia o servidor (uvicorn)
thausem/
  config.py             configuração por variáveis de ambiente
  profiles.py           modos, formatos e durações, regiões do HUD, cor, áudio, plataformas
  media.py              ffprobe/ffmpeg: faixas, áudio, quadros, proxy, miniaturas, encoder
  analysis.py           sinais por janela de 0,25 s, abates no kill feed, tempo morto
  autoedit.py           eventos -> rounds/lutas -> partes -> seleção -> efeitos -> cortes 9:16
  retime.py             velocidade com rampas e mapa origem -> saída
  render.py             render em segmentos + mixagem/loudness, quadro exato
  overlay.py            textos em ASS: gancho, legenda palavra a palavra, contador de abates
  captions.py           legendas com faster-whisper (opcional), vocabulário de cada jogo
  commands.py           operações de edição pedidas por comando (cor, ritmo, estilos, cortes...)
  command_parser.py     entendedor de comandos em português (offline): reclamações, estilos, erros de digitação
  brief.py              pedido inicial: duração, lances, ordem, ritmo e cortes, nos três modos
  ai.py                 extra opcional e desligado: comandos livres com o Claude
  beats.py              BPM, batidas, drop e cortes na batida
  sfx.py                whoosh e impacto sintetizados
  publish.py            títulos, capítulos, hashtags, thumbnails
  server.py             API FastAPI, fila de tarefas, login, envio em partes
  web/                  interface (HTML/CSS/JS puro, sem build)
  assets/fonts/         fonte Anton (OFL) para os textos
tests/                  vídeos sintéticos com abates em tempos conhecidos + testes
deploy/                 Caddyfile e nginx.conf
Dockerfile, docker-compose.yml, docker-compose.gpu.yml
```

## Testes

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

Os testes geram vídeos "tipo CS2/LoL" com abates em tempos conhecidos e
verificam:
- **detecção:** cada abate é detectado, com 2K/3K e no máximo 5 por round;
- **duração:** bate com o pedido (±0,15 s) em todos os modos, inclusive perto
  da duração do vídeo;
- **cortes verticais:** ficam na faixa de cada plataforma e de cada jogo;
- **tela cinza do LoL:** fica de fora;
- **render:** sai com o tamanho, a duração, BT.709, -14 LUFS e ≤ -1 dBTP
  certos;
- **ferramentas de edição:** congelar, transições, volume por clipe, textos,
  efeitos e logo, inclusive uma exportação com tudo junto na duração exata;
- **gravação corrompida:** não trava a análise;
- **comandos sem IA:** mais de cem frases em português (incluindo
  reclamações, estilos e erros de digitação) viram as operações certas, e cada
  operação muda o projeto como esperado (o extra do Claude é testado com um
  cliente simulado, sem rede);
- **pedido inicial:** pedidos de LoL, CS2 e Livre mudam a duração, os lances
  escolhidos (só 3K, por exemplo), a ordem e os cortes, e os comandos do pedido
  são aplicados depois da pré-edição;
- **legendas automáticas:** começam depois da análise, acompanham um corte
  sem transcrever de novo, respeitam a correção à mão e trocam de idioma;
- **API:** login, envio com retomada, edição, exportação e download.

O GitHub Actions roda os testes e monta a imagem Docker a cada push.

## Personalização

As regiões do HUD (kill feed, banner) estão em `thausem/profiles.py` em
coordenadas 0–1 de uma tela 16:9, presas à borda (o editor recalcula para
ultrawide). Se você joga com HUD reduzido ou escala diferente, ajuste ali. Os
pesos dos sinais, o contexto antes/depois, a câmera lenta, o zoom, as durações
e o look de cor também ficam nesse arquivo.
