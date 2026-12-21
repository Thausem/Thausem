# Análise: DaVinci Resolve, edições de LoL/CS2 e os algoritmos das plataformas

Este documento explica as decisões por trás do Thausem Editor: o que foi
aproveitado do DaVinci Resolve, o que costuma dar certo em vídeos de League
of Legends e Counter-Strike 2 e como cada ponto virou uma função do editor.

---

## 1. DaVinci Resolve: o que dá para (e o que não dá para) aproveitar

### 1.1 Um esclarecimento importante: o Resolve não é open source

O DaVinci Resolve é **software proprietário** da Blackmagic Design. A versão
gratuita é *freeware* (grátis para usar), mas o código-fonte **não é
público**. Não existe uma "base de código" do Resolve para estudar, fazer fork
ou reaproveitar. O que dá para analisar é:

* a **arquitetura de produto** (como o fluxo de trabalho é organizado);
* o **pipeline de cor e de áudio** que ele expõe ao usuário;
* a **API de scripting** (Python/Lua, módulo `DaVinciResolveScript`), que
  automatiza projetos, timelines e renderização. O acesso por scripts externos
  tem restrições na versão gratuita, que mudam conforme a versão.

Por isso o Thausem foi construído sobre o **FFmpeg**, que é open source e é o
mesmo motor que editores livres como Kdenlive (via MLT), Shotcut e OpenShot
usam para decodificar, filtrar e codificar.

### 1.2 Arquitetura do Resolve e o equivalente no Thausem

| Resolve (página) | O que faz | No Thausem |
|---|---|---|
| **Media** | importa e organiza a mídia | tela inicial: envio do arquivo ou caminho local; gera proxy se o codec não toca no navegador |
| **Cut** | edição rápida, "source tape", detecção de cenas | timeline com curva de intensidade, clipes arrastáveis, divisão (S), entrada/saída (I/O) |
| **Edit** | timeline completa, trims, velocidade | lista ordenável de clipes com velocidade e zoom por clipe, desfazer/refazer |
| **Fusion** | composição / efeitos | zoom de impacto, câmera lenta, texto de gancho, fundo desfocado no 9:16 |
| **Color** | correção primária (nós) → look (nós seriais) | 1) correção **automática** medida no vídeo (brilho, gama, contraste, saturação) + 2) **look do modo** (LoL/CS2) por cima |
| **Fairlight** | mixagem, dinâmica, normalização de loudness | volume, passa-alta, compressor, música com *ducking* (sidechain), normalização em **LUFS** em duas passadas + limitador |
| **Deliver** | presets de exportação | presets YouTube 16:9 (720p–4K, até 60 fps) e 9:16 1080×1920 para TikTok/Reels/Shorts |
| *Smart Reframe* (Studio) | reenquadra 16:9 → 9:16 | recorte vertical com posição/zoom ajustáveis, ou vídeo inteiro com fundo desfocado |

Ideias do Resolve que o editor segue:

1. **Correção antes do look.** No Color, a boa prática é normalizar a
   imagem e só depois aplicar estilo. O Thausem mede luminância e saturação
   médias e corrige para uma referência antes de aplicar o look de cada modo.
2. **Edição não destrutiva.** Tudo é um projeto JSON (tempos, velocidade,
   zoom, cor, áudio). O arquivo original nunca é alterado e o render pode ser
   refeito a qualquer momento.
3. **Loudness como métrica.** O Fairlight trabalha com medidores LUFS. As
   plataformas normalizam o áudio para perto de -14 LUFS, então o Thausem
   mede e corrige para esse alvo.

---

## 2. O que funciona nas plataformas (2026)

> As plataformas **não publicam** os pesos exatos dos seus algoritmos. Os pontos
> abaixo vêm de declarações públicas (Instagram/Mosseri, YouTube/Creator
> Insider) e de análises de terceiros. Por isso o editor deixa tudo
> ajustável: são boas práticas, não garantias.

### 2.1 Sinais em comum

* **Retenção / tempo assistido** é o sinal central nas três plataformas. No
  Reels, os **primeiros 3 segundos** decidem se a pessoa fica.
* **Taxa de conclusão e replays/loops** pesam muito em vídeos curtos (TikTok,
  Shorts). Um final seco que "emenda" no começo aumenta os replays.
* **Compartilhamentos e salvamentos** valem mais que curtidas no TikTok.
* No **YouTube**, a satisfação do espectador (pesquisas pós-vídeo, retenção
  ao longo do vídeo, retorno ao canal) ganhou peso sobre o tempo bruto.
  Nos **Shorts**, o que mais conta é a taxa de "não pular" (*swipe-through*),
  os loops e os compartilhamentos.

### 2.2 Duração e formato

| Plataforma | Limite técnico | Faixa usada pelo editor | Por quê |
|---|---|---|---|
| TikTok | longo | **15–34 s** (ideal ~24 s) | conclusão alta e loop; clipe de gameplay raramente segura mais que isso |
| Instagram Reels | até 20 min (recomenda ≤ 3 min para não seguidores) | **12–30 s** (ideal ~20 s) | os 3 s iniciais decidem; curto e direto |
| YouTube Shorts | 3 min | **20–58 s** (ideal ~40 s) | dá espaço para um compilado ou um round inteiro |
| YouTube (longo) | — | **o tempo que você escolher** | abertura com gancho + destaques em ordem cronológica |

Formato vertical 1080×1920 com **área segura**: o topo (~10%) e a base
(~20–25%) ficam cobertos pela interface do app. O texto do gancho fica logo
abaixo da faixa de cima, e as guias tracejadas aparecem na prévia.

### 2.3 O que faz sucesso em edições de **League of Legends**

* **Teamfights e multi-kills** (double → penta), roubos de Barão/Dragão,
  outplays 1vX e escapes com pouca vida.
* **Contexto curto antes da luta**: o público precisa ver o *engage*
  (~4–6 s antes do primeiro abate), senão não entende o outplay.
* **Corte quando a tela fica cinza** (morte), porque tempo morto derruba a
  retenção.
* Cor **saturada e vibrante** (o jogo é colorido) e áudio das habilidades e do
  anunciador bem presente.
* Vertical: a câmera travada deixa o campeão **no centro da tela**, então o
  recorte central funciona. Para lutas grandes, o layout "inteiro + fundo
  desfocado" mostra mais contexto.

### 2.4 O que faz sucesso em edições de **Counter-Strike 2**

* **Abates em sequência**: clutch (1vX), ace, 4k, *one taps*, *flicks*,
  *wallbangs* e AWP.
* Ritmo **seco e rápido**: ~2–3 s antes do abate e ~1–1,5 s depois.
* **Zoom de impacto + câmera lenta** no abate decisivo, que é a assinatura
  das edições de CS.
* **Mira no centro**: o recorte 9:16 central quase sempre funciona.
* Cor com **mais contraste e nitidez** (silhuetas mais legíveis); áudio com
  compressor para segurar os picos dos tiros sem estourar.

### 2.5 Estrutura de retenção usada pelo editor

* **YouTube longo:** abertura com o melhor momento (3–5 s, "cold open"),
  depois os destaques em ordem cronológica. Os momentos com vários picos
  juntos (multi-kill ou luta longa) têm prioridade.
* **Cortes únicos (TikTok/Reels/Shorts):** começa a **1–2,5 s do primeiro
  pico** (a ação aparece já no primeiro segundo) e termina **logo depois do
  último pico** (final seco, bom para loop). Texto de gancho nos primeiros
  2,5 s.
* **Compilado:** o **2º melhor** momento abre (gancho), os outros vêm no meio
  e o **melhor fecha**, em câmera lenta. Assim a pessoa fica até o fim e
  o final pede replay.

---

## 3. Como o editor "enxerga" o vídeo

Não há OCR nem rede neural. A análise é leve, roda na CPU e usa só
FFmpeg + NumPy, numa grade de 0,25 s:

| Sinal | Como é medido | Bom para |
|---|---|---|
| `loudness` | RMS em dB | lutas, explosões, anunciador |
| `transient` | fluxo espectral em 1,5–8 kHz | tiros, headshots, habilidades |
| `motion` | diferença média entre quadros (192×108) | flicks, ação |
| `scene` | diferença de histograma | trocas de câmera (modo livre) |
| `hud` | atividade nas regiões do HUD, descontado o movimento global | kill feed do CS2, banner de anúncio e kill feed do LoL |
| `vermelho no feed` | proporção de pixels vermelhos no kill feed | no CS2, os **seus** abates aparecem com borda vermelha |
| `tela cinza` | saturação bem abaixo da mediana do vídeo | morte no LoL (penaliza o trecho) |

Cada modo combina esses sinais com pesos diferentes
(`thausem/profiles.py`), suaviza a curva, acha os picos, monta os
"momentos" (pico + contexto, juntando picos próximos) e escolhe os melhores
até completar o tempo pedido.

### Limitações conhecidas

* As regiões do HUD supõem a **interface padrão em 16:9**. HUD reduzido,
  *ultrawide* (21:9) ou modo espectador/replay podem exigir ajuste das regiões
  em `profiles.py`.
* A detecção é heurística: em partidas muito barulhentas o editor pode
  escolher um trecho só "alto". Por isso a curva de intensidade aparece na
  timeline e qualquer clipe pode ser ajustado à mão.
* A prévia de cor no navegador é aproximada. O render final usa os filtros
  do FFmpeg.

### Próximos passos possíveis

* OCR do kill feed (nomes, armas, headshot) para identificar o *seu* abate
  em qualquer HUD.
* Detecção de *beats* da música para sincronizar os cortes com o ritmo.
* Legendas automáticas da sua voz (Whisper) para Reels/TikTok.
* Aprender com as suas correções manuais, ajustando os pesos do modo ao seu
  estilo.

---

## Fontes consultadas (algoritmos e durações, 2026)

* [Metricool: How Social Media Algorithms Work, 2026 ranking signals](https://metricool.com/social-media-algorithm)
* [Hootsuite: TikTok algorithm](https://blog.hootsuite.com/tikTok-algorithm/)
* [vidIQ: How the YouTube Algorithm Works in 2026](https://vidiq.com/blog/post/youtube-algorithm/)
* [Digital Applied: How social media algorithms work (2026)](https://www.digitalapplied.com/blog/how-social-media-algorithms-work-2026)
* [Buffer: How long should Instagram Reels be? (2,7 mi de reels)](https://buffer.com/resources/instagram-reels-length)
* [Descript: How long can YouTube Shorts be](https://www.descript.com/blog/article/how-long-can-youtube-shorts-be)
* [Piktochart: How long should YouTube Shorts be in 2026](https://piktochart.com/blog/how-long-youtube-shorts/)
* [Kapwing: Social media video aspect ratios and sizes](https://www.kapwing.com/resources/social-media-video-aspect-ratios-and-sizes-the-2025-guide/)
