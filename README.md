# Thausem Editor

Editor de vídeo local para gameplay com **pré-edição automática** em três
modos:

| Modo | O que prioriza |
|---|---|
| **Livre** | qualquer vídeo: volume, transientes, movimento e trocas de cena |
| **League of Legends** | teamfights e abates (anúncios no banner central, kill feed, picos de áudio); corta a tela cinza da morte |
| **Counter-Strike 2** | abates (entradas novas e borda vermelha no kill feed), tiros e flicks; zoom de impacto e câmera lenta |

Você envia a gameplay, escolhe o modo e a duração final, e o editor:

1. **Analisa** imagem e áudio (FFmpeg + NumPy, sem GPU).
2. **Corta** as melhores partes até a duração escolhida, com uma abertura de
   gancho para o YouTube.
3. **Corrige a cor** (correção automática medida no vídeo + look do modo).
4. **Trata o áudio**: compressor, passa-alta, música opcional com *ducking* e
   normalização para **-14 LUFS**.
5. **Gera os cortes verticais 9:16** para **TikTok**, **Instagram Reels** e
   **YouTube Shorts**, cada um na faixa de duração da plataforma, com texto de
   gancho, recorte central ou fundo desfocado, e final seco para loop.

Tudo o que é feito automaticamente pode ser **corrigido à mão**: arrastar as
bordas dos clipes na timeline, reordenar, ligar/desligar, dividir, mudar
velocidade e zoom, ajustar a cor e o áudio, editar o texto e o enquadramento
dos cortes. Também dá para desfazer e refazer (Ctrl+Z / Ctrl+Shift+Z).

A análise de por que cada decisão foi tomada (DaVinci Resolve, o que funciona
em edições de LoL/CS2 e os algoritmos das plataformas) está em
[`docs/ANALISE.md`](docs/ANALISE.md).

## Instalação

Requisitos: **Python 3.10+** e **FFmpeg** (com `ffmpeg` e `ffprobe` no PATH).

```bash
# FFmpeg: Windows -> winget install Gyan.FFmpeg | macOS -> brew install ffmpeg | Linux -> apt install ffmpeg
pip install -r requirements.txt
python run.py
```

O navegador abre em `http://127.0.0.1:8765`. Os projetos ficam em
`./workspace` (mude com a variável `THAUSEM_WORKSPACE`).

## Uso

1. **Novo projeto**: arraste o vídeo (ou informe o caminho, para não copiar
   arquivos grandes), escolha o modo, a duração final (`mm:ss`) e quantos
   cortes por plataforma você quer.
2. Aguarde a análise. Uma partida de 30 min leva poucos minutos na CPU.
3. **Revise**:
   * a **curva laranja** na timeline mostra a intensidade, e os pontos brancos
     são os picos detectados;
   * azul = destaque, roxo = abertura (gancho), vermelho = câmera lenta/zoom;
   * **Editado/Original** alterna entre tocar só os cortes ou o vídeo bruto;
   * segure **Antes/Depois** para comparar a cor.
4. Na aba **Shorts**, clique em *Editar* em um corte: a prévia passa para 9:16 e
   a timeline mostra só os clipes daquele corte.
5. Para recalcular tudo com outro modo ou outra duração, use **⚡ Pré-editar**.
6. Em **Exportar**, escolha resolução, fps e qualidade e marque o que quer
   renderizar.

### Atalhos

| Tecla | Ação |
|---|---|
| Espaço | play/pause |
| S | dividir o clipe no cursor |
| A | novo clipe no cursor |
| I / O | definir entrada / saída do clipe selecionado |
| Delete | remover o clipe selecionado |
| ← / → | 1 quadro (Shift: 1 s) |
| J / L | -5 s / +5 s |
| Ctrl+Z / Ctrl+Shift+Z | desfazer / refazer |
| Roda do mouse na timeline | zoom (Shift: rolar) |
| Duplo clique na timeline | novo clipe |

## Estrutura

```
run.py                  inicia o servidor local e abre o navegador
thausem/
  profiles.py           modos (pesos, regiões do HUD, ritmo, cor, áudio) e plataformas
  media.py              ffprobe/ffmpeg: leitura de áudio e quadros, proxy, fontes
  analysis.py           sinais por janela de 0,25 s e curva de intensidade por modo
  autoedit.py           picos → momentos → seleção para a duração → cortes 9:16
  render.py             render em 2 etapas (segmentos + concatenação/áudio global)
  server.py             API FastAPI + arquivos da interface
  web/                  interface (HTML/CSS/JS puro)
tests/                  vídeo sintético com abates em tempos conhecidos + testes
docs/ANALISE.md         análise e justificativas
```

## Testes

```bash
pip install pytest httpx
python -m pytest -q tests
```

Os testes geram um vídeo "tipo CS2" com abates em tempos conhecidos e
verificam que cada abate é detectado, que a duração final bate com o alvo em
todos os modos, que os cortes respeitam a faixa de cada plataforma e que o
render 16:9 e 9:16 sai com o tamanho e a duração corretos.

## Personalização

As regiões do HUD (kill feed etc.) estão em `thausem/profiles.py` em
coordenadas normalizadas (0–1). Se você joga com HUD reduzido ou em
*ultrawide*, ajuste ali. Os pesos dos sinais, o pré-roll/pós-roll, a câmera
lenta, o zoom e o look de cor também ficam nesse arquivo.
