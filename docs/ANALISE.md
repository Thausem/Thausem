# Análise: DaVinci Resolve, o que faz sucesso em LoL e CS2, e as decisões do editor

Este documento explica as decisões do Thausem Editor:
- o que dá para aproveitar do DaVinci Resolve;
- o que os algoritmos do YouTube, do TikTok e do Instagram recompensam;
- quais durações fazem sucesso em cada jogo;
- o que um editor profissional ajusta antes de postar, e como cada ponto virou
  uma função do editor.

A última parte conta o que a revisão da primeira versão encontrou e corrigiu.

> As plataformas **não publicam** os pesos dos seus algoritmos. O que está aqui
> vem de declarações públicas, das páginas de ajuda oficiais e de estudos de
> terceiros (fontes no fim). São boas práticas, não garantias, e por isso todo
> valor gerado pelo editor pode ser mudado à mão.

---

## 1. DaVinci Resolve

### 1.1 O Resolve não é open source

O DaVinci Resolve é **software proprietário** da Blackmagic Design. A versão
gratuita é *freeware*: grátis para usar, mas o código-fonte **não é público**,
então não existe uma base de código para estudar ou reaproveitar. Dá para
analisar a arquitetura de produto, o pipeline de cor e de áudio que ele expõe
e a API de scripts (`DaVinciResolveScript`), que tem restrições na versão
gratuita.

Por isso o Thausem usa o **FFmpeg**, que é open source. É o mesmo motor de
editores livres como Kdenlive (via MLT), Shotcut e OpenShot.

### 1.2 As páginas do Resolve e o equivalente no Thausem

| Resolve | O que faz | No Thausem |
|---|---|---|
| **Media** | importa e organiza | envio em partes com retomada, vídeo leve (540p) para a prévia na web, leitura de todas as faixas de áudio |
| **Cut** | edição rápida, detecção de cenas | pré-edição automática por modo, timeline com miniaturas, forma de onda, curva de intensidade, abates e tempo morto |
| **Edit** | trims, velocidade, retime, transições | arrastar bordas com encaixe, dividir, reordenar, velocidade com rampa, zoom com ponto de foco, congelar quadro, escurecer/flash/dissolver, faixa da sequência final, desfazer/refazer |
| **Fusion** | textos e efeitos | textos livres com modelos (título, hype, legenda inferior, chamada), gancho animado, legenda palavra a palavra, contador 2K/3K/ACE, zoom de impacto, logo/marca d'água |
| **Color** | correção primária e depois o look | correção automática (níveis, gama, contraste, saturação) + look do modo + LUT `.cube` + temperatura/tinta + nitidez na resolução final |
| **Fairlight** | mixagem, dinâmica, loudness | faixas separadas (jogo, voz), volume/mudo por clipe, cadeia de voz, ducking, música no tempo da batida, efeitos sonoros automáticos e colocados à mão, -14 LUFS com pico verdadeiro ≤ -1 dBTP |
| **Deliver** | exportação | H.264 nas especificações de upload do YouTube, verticais 1080×1920, NVENC/QSV automáticos, fila com progresso |
| *Smart Reframe* | reenquadra 16:9 em 9:16 | recorte com posição/zoom, inteiro com fundo desfocado, ou facecam em cima; kill feed preservado no CS2 |

Três princípios do Resolve que o editor segue:

1. **Corrigir antes de estilizar.** A imagem é normalizada com base no que foi
   medido e só depois recebe o look do modo.
2. **Edição não destrutiva.** O projeto é um JSON (tempos, velocidades, cor,
   áudio, textos). O original nunca é alterado.
3. **Loudness como métrica.** O áudio é medido em LUFS no arquivo final, e o
   editor mostra o valor ao lado de cada exportação.

---

## 2. O que os algoritmos recompensam (2026)

| Sinal | YouTube (longo) | Shorts | TikTok | Reels |
|---|---|---|---|---|
| Retenção / tempo assistido | **principal**, junto com a satisfação (pesquisas, retorno ao canal) | taxa de "não pular" | **principal** | os **3 primeiros segundos** decidem |
| Ver até o fim / rever | importa | loops contam | **muito**, final que emenda no começo | importa |
| Compartilhar / salvar | importa | importa | vale mais que curtida | envios por DM pesam muito |
| Clique (CTR) | thumbnail + título | — | — | capa |

O que isso muda na edição:

- **Gancho imediato:** o vídeo longo abre com o melhor lance (3–5 s), e cada
  corte vertical começa a 1–2 s da primeira ação, com o texto de gancho nos
  primeiros 2,5 s.
- **Sem tempo morto:** tela cinza da morte, freeze time, andar até o bomb ou a
  lane não entram, ou entram acelerados.
- **Final seco nos verticais:** o corte termina logo depois do último lance,
  o que ajuda o loop.
- **Legendas gravadas nos verticais:** cerca de metade dos Reels é vista sem
  som, e legendas aumentam o tempo assistido.
- **TikTok de 1 min ou mais:** o programa de Recompensas só paga vídeos acima
  de 1 minuto. Por isso existe o "compilado 1 min+" opcional.

---

## 3. Padrões de duração de sucesso

### 3.1 Vídeo longo (YouTube)

| Jogo | O que funciona | Formatos no editor (mín.–máx., ideal) |
|---|---|---|
| **League of Legends** | Os canais de highlights de partida (League of Clips e afins) ficam em **8–12 min**. Montagens de jogadas ficam em **3–8 min**. Partidas comentadas ou resumidas, em 15–25 min. | Highlights 8–12 min (10) · Montagem 3–8 min (5), crescendo · Resumida 15–25 min (18) |
| **Counter-Strike 2** | **Frag movies de 1–3 min**, com **6–10 lances fortes** e **o melhor no final**. Highlights de partida em 6–12 min. | Frag movie 1–3 min (2), crescendo · Highlights 6–12 min (8) · Resumida 15–25 min (18) |
| **Livre** | Gaming em geral: 10–25 min para retenção e anúncios. Compilados curtos de 1–3 min. | Melhores momentos 5–12 min (8) · Montagem 1–3 min (2) · Resumo 15–25 min (18) |

A duração é sempre a que você escolher: o formato só preenche o valor ideal e
define a ordem (cronológica com gancho, ou crescendo até o melhor lance) e
quanto contexto entra em volta de cada lance.

### 3.2 Cortes verticais

| Plataforma | Limite técnico | Livre | LoL | CS2 | Por quê |
|---|---|---|---|---|---|
| TikTok | vários minutos | 15–34 s (24) | 20–45 s (32) | 15–35 s (25) | ver até o fim e loop; o LoL precisa do engage para a luta fazer sentido |
| Reels | até 20 min (até 3 min para ser recomendado) | 12–30 s (20) | 15–35 s (25) | 12–30 s (20) | os 3 s iniciais decidem; curto e direto |
| Shorts | 3 min | 20–50 s (35) | 20–55 s (40) | 15–45 s (30) | taxa de "não pular" e loops; dá para um round ou uma luta inteira |
| TikTok 1 min+ | — | 61–90 s (70) | 61–90 s (70) | 61–90 s (70) | Recompensas do TikTok |

Pesquisas de 2026 com clipes de gaming apontam 15–45 s como a faixa de melhor
retenção. Um lance de CS2 se explica em 15 s, mas uma teamfight de LoL precisa
de mais.

---

## 4. O que um editor profissional ajusta, e como o Thausem faz

### 4.1 Corte e ritmo

| Ajuste | Como o editor faz |
|---|---|
| Achar os lances | **CS2:** entradas novas no kill feed, com borda vermelha = abate seu, mais tiros e flicks. **LoL:** banner de anúncio, kill feed, picos de áudio e ação. **Livre:** volume, transientes, movimento e trocas de cena. |
| Agrupar | Os abates viram **rounds** (CS2: até 25 s entre abates, no máximo 5 por round, 12 s parado quebra) ou **lutas** (LoL: até 12 s, a morte quebra). Os rótulos ficam 2K/3K/4K/ACE ou "Teamfight (n abates)". |
| Contexto | **LoL:** 6 s antes (o engage). **CS2:** 3 s antes e 1,5 s depois. O formato multiplica isso (o resumo tem o dobro de contexto). |
| Entre um abate e outro | Curto: segue sem corte. Médio: nas montagens e no frag movie, acelerado de 1,4 a 1,6x com rampa; nos highlights, segue normal. Longo: corte seco. |
| Bordas | Não começam nem terminam em tempo morto. Caem no vale do áudio (não cortam um tiro ao meio) e encaixam na troca de cena se houver uma perto. |
| Duração exata | Escolhe os melhores rounds até o tempo pedido e ajusta para dar ±0,1 s. Se faltar material, dá mais contexto. Se o pedido for perto da duração do vídeo, volta os acelerados ao normal e fecha cortes. |
| Ordem | Highlights: cronológico com gancho. Montagem e frag movie: **crescendo**, o melhor por último. Compilado vertical: o 2º melhor abre, o melhor fecha. |
| Efeitos | Câmera lenta (CS2 0,5x, LoL 0,6x) com rampa suave e zoom de impacto (CS2 1,15x, LoL 1,06x) só nos melhores lances (15–25%). Movimento suavizado por mistura ou fluxo óptico. Whoosh e impacto sintetizados. |
| Música | BPM e batidas (programação dinâmica). Cortes secos andam até a batida (±0,35 s) e o *drop* cai no lance principal. |

### 4.2 Imagem

| Ajuste | Como o editor faz |
|---|---|
| Níveis, gama, contraste | Medidos no vídeo (pretos/brancos em percentis, brilho médio) e aplicados só na luminância, sem saturar junto. |
| Saturação e vibrance | O LoL é colorido: saturação 1,18. O CS2 precisa de silhuetas legíveis: contraste 1,12 e mais nitidez. A vibrance satura mais o que está pouco saturado. |
| Balanço de branco | Temperatura e tinta. |
| LUT | `.cube` próprio, com intensidade de 0 a 100%. |
| Nitidez | Aplicada **na resolução final** (depois da escala), onde rende mais. |
| HDR | Convertido para SDR BT.709 (tonemap Hable). As tags BT.709 vão no arquivo, para a cor não "lavar" no upload. |
| Enquadramento | 16:9 direto. O **ultrawide** é mantido até 2,4:1. 4:3 ou outros vão com fundo desfocado. |
| Vertical 9:16 | Recorte central ajustável, inteiro com fundo desfocado, ou **facecam** em cima com o jogo embaixo. No CS2, o kill feed aparece no topo. |
| Taxa de quadros | Constante, a da gravação até 60 fps (o NTSC 59,94 é respeitado). |

### 4.3 Áudio

| Ajuste | Como o editor faz |
|---|---|
| Faixas do OBS | Lê todas. Detecta o microfone gravado num canal só e corrige. Detecta a faixa que só repete a mistura (para não dobrar a voz). Papel de cada faixa: jogo, voz ou desligada. |
| Jogo | Passa-alta em 30 Hz e compressor (segura tiros e explosões). |
| Voz | Passa-alta, redução de ruído, menos "embolado" em 250 Hz, presença em 3,2 kHz, de-esser e compressor. |
| Música | Ducking forte sob a voz e leve sob o jogo. Volume e início ajustáveis. |
| Câmera lenta | O som acompanha, grave (estilo frag movie) ou com o tom mantido. |
| Loudness | **-14 LUFS** integrado, medido e corrigido em passadas. Limitador com sobreamostragem 4x e teto de -1,9 dBFS. O pico verdadeiro é medido **no arquivo final** e, se passar de -1 dBTP, só o áudio é refeito com teto menor. |
| Fades | 0,15 s na entrada e 1 s na saída do longo. Nos verticais, quase nenhum, para não quebrar o loop. |

### 4.4 Texto na tela

| Ajuste | Como o editor faz |
|---|---|
| Gancho | Frase curta do modo ("3K LIMPO", "TEAMFIGHT INSANA"...) nos 2,5 s iniciais, com animação de "pop". |
| Legendas | Faster-whisper, palavra a palavra. Só os trechos usados são transcritos. Nos verticais: blocos de até 3 palavras em caixa alta, com a palavra atual em amarelo. No longo: legenda comum, em `.srt` (ou gravada, se você quiser). |
| Contador | 2K, 3K, 4K e ACE no instante de cada abate seu (CS2). |
| Área segura | O texto fica fora do que a interface de cada app cobre (topo, base, lateral direita). As guias aparecem na prévia. |

### 4.5 Entrega e publicação

| Item | Padrão seguido |
|---|---|
| Vídeo | H.264 High, 4:2:0, **GOP fechado de meia taxa de quadros**, 2 B-frames, CRF com teto de bitrate pela tabela do YouTube (1080p30 8 Mbps, 1080p60 12, 1440p 16/24, 4K 40/60), *faststart* |
| Áudio | AAC 48 kHz estéreo, 384 kbps no longo e 256 kbps nos verticais |
| Tela final | 5–20 s opcionais para os elementos finais do YouTube |
| Título | Até 100 caracteres, com o que importa nos primeiros ~60. Com 3 ou mais abates: "N abates em X minutos — CS2" |
| Capítulos | O primeiro em 00:00, pelo menos 3, cada um com 10 s ou mais (senão o YouTube ignora). Os blocos curtos são juntados. |
| Hashtags | As 3 primeiras aparecem acima do título. Mais de 15 faz o YouTube ignorar todas. Os verticais levam 3 a 5, e o Shorts leva `#shorts`. |
| Thumbnail | 1280×720, JPG abaixo de 2 MB. Quadros candidatos perto dos melhores lances, nítidos e sem tela cinza, com texto grande. Ou o quadro atual. |

### 4.6 Ferramentas manuais depois da pré-edição

A pré-edição entrega um corte pronto, mas o que diferencia um vídeo bom de um
excelente é o acabamento à mão. As ferramentas escolhidas são as que os
editores de frag movie, montagem de LoL e cortes verticais usam o tempo todo,
sem chegar em recursos de cinema (keyframes livres, rastreamento):

| Ferramenta | Por que importa para o algoritmo | Como funciona |
|---|---|---|
| **Congelar quadro** (+ zoom lento) | Segura o olho no momento do ACE/pentakill e dá o "respiro" antes do próximo lance: menos gente sai nos primeiros segundos. | Até 10 s, o som do jogo pausa e a música segue. Não muda o resto da timeline. |
| **Zoom com ponto de foco** | No celular o HUD fica pequeno: aproximar a mira, o kill feed ou a luta deixa o lance legível no vertical. | Clique na prévia onde o zoom deve aproximar; vale também para o zoom de impacto automático. |
| **Emendas e transições** | Num vídeo longo, corte seco de imagem e som a cada lance cansa e denuncia a montagem; som contínuo e uma passagem curta fazem os lances parecerem um vídeo só. | Estilo para o vídeo todo (suave, dinâmico, cinema, seco) e 18 transições para uma emenda só. O som se mistura em todo corte. Nenhuma muda a duração: a continuação do clipe anterior é misturada no começo do próximo. |
| **Replay e impacto** | Mostrar de novo o melhor lance em câmera lenta é o padrão das transmissões e segura quem ia sair. | Repete o lance a 0,5× com chicote na entrada e na saída; o impacto é um zoom rápido no momento marcado. |
| **Mídia própria e narração** | Intro curta, meme e voz por cima dão identidade ao canal. | Vídeos entram na sequência, imagens ficam por cima, sons e narração seguem o clipe em que estão. |
| **Esconder área** | Nick, chat e notificação podem expor dados ou render denúncia. | Desfoque, pixelado ou tarja, no vídeo todo ou num trecho, no principal e nos verticais. |
| **Cor e som por clipe** | Um lance escuro ou alto demais no meio destoa do resto. | Brilho, contraste, saturação, volume e entrada gradual só daquele clipe. |
| **Volume por clipe** | Tira o grito fora de hora, o alt-tab ou o lobby, sem mexer no resto da mixagem. | 0–200% ou mudo, com rampa de 12 ms para não estalar. |
| **Textos livres** | O texto nos primeiros 3 s diz por que assistir (retenção) e a chamada no fim pede o seguir/inscrever (engajamento). | Modelos prontos, 3 estilos, 4 entradas, posição e tamanho por arrasto, sempre dentro da área segura nos verticais. Cada corte tem os próprios textos. |
| **Efeitos sonoros à mão** | Whoosh na transição e impacto no abate dão a sensação de "edição profissional" que o público desses jogos espera. | O som é encaixado para o ponto de impacto cair no tempo marcado (o whoosh começa 0,4 s antes). |
| **Logo / marca d'água** | Marca o canal quando o corte é repostado. | Opacidade e canto ajustáveis; nos verticais, longe dos botões e da descrição de cada app. |

Tudo isso aparece na **faixa da sequência**: o vídeo no tempo final, com os
clipes, os textos e os efeitos, para arrastar e ver o resultado sem fazer
contas de câmera lenta ou de quadro congelado.

### 4.7 Comandos e legendas automáticas em PT-BR

**Comandos.** Boa parte das correções que um editor faz depois de assistir é
dita em uma frase: "mais contraste", "o começo tá lento, tira 5 segundos",
"câmera lenta no ACE". A barra de comandos aceita essas frases e aplica a mesma
edição que os botões fariam, com Ctrl+Z desfazendo o comando inteiro.

- **Entendedor local (offline):** regras para português informal, com
  sinônimos, números por extenso ("vinte e cinco segundos"), tempos ("1:20",
  "um minuto e meio"), vários pedidos na mesma frase e o alvo ("no TikTok",
  "nos cortes", "em tudo"). Cobre os ajustes do dia a dia: duração, cor, som,
  cortes, câmera lenta, congelar, transições, textos, efeitos, enquadramento
  dos verticais, legendas, logo e exportação.
- **Reclamações viram correção:** quem assiste e não gosta descreve o
  problema, não a solução. "Tá escuro" clareia (brilho e meios-tons), "a voz
  tá baixa" sobe a voz e liga o abaixamento da música, "a música tá abafando a
  voz" faz o contrário na música, "o som tá estourando" baixa o volume final e
  liga o compressor, "o final ficou seco" escurece o fim, "não dá pra ver o
  abate" põe câmera lenta nos abates. Antes, "tá escuro" escurecia ainda mais:
  o entendedor lia "escuro" como pedido.
- **Ritmo por região:** "o meio tá arrastado" tira o tempo parado antes e
  depois de cada lance só no terço do meio, guardando 1 s antes e 0,7 s depois
  do abate no CS2 (1,8 s e 1,2 s no LoL, onde a luta precisa de contexto).
  "Tá muito corrido" faz o contrário, sem repetir imagem do clipe vizinho.
- **Estilos:** "trailer", "dinâmico", "limpo", "profissional", "retrô",
  "sombrio", "engraçado" e "viral" são conjuntos fixos de ajustes. O trailer,
  por exemplo, usa cor impactante, escurecer entre os cortes, câmera lenta nos
  3 melhores lances, uma subida no começo e o final escurecendo. Ctrl+Z desfaz
  o estilo inteiro.
- **Escrita informal:** abreviações, letras repetidas e erros de digitação
  (distância de edição 1 ou 2, só contra as palavras que o editor conhece, e
  nunca numa palavra que as regras já entendem). O editor mostra como
  entendeu.
- **Claude para pedidos livres:** as regras cobrem o dia a dia, mas não "faz
  parecer um documentário do meu comeback". Com uma conta conectada, o que as
  regras não entendem por inteiro vai para o Claude, que devolve as mesmas
  operações dos botões, com os mesmos limites. O que elas entendem continua
  rodando na hora, sem custo. Sem conexão ou com erro, vale o entendedor local,
  e o que ficou de fora volta com sugestões para clicar.
- **O editor confere tudo:** cada operação tem limites (velocidade 0,1–8×,
  zoom 1–3×, cor dentro da faixa), e o que não dá para fazer volta como aviso
  em português, sem mudar nada.

**Legendas em PT-BR.** Legendas aumentam o tempo assistido nos verticais
(metade dos Reels é vista sem som) e o `.srt` ajuda a busca do YouTube. Por
isso elas são automáticas desde a criação do projeto:

- **Modelo:** `small` por padrão. O `base` errava demais em português, e o
  `medium` só vale a pena com placa de vídeo.
- **Vocabulário do jogo:** o Whisper recebe um contexto com os termos de cada
  modo (AWP, clutch, defusar; Barão, Arauto, gank), para escrever esses termos
  do jeito certo. Trechos em que o modelo só repete esse contexto, sem fala,
  são descartados.
- **Acompanham a edição:** as palavras ficam guardadas com o tempo da
  gravação original, por idioma. Depois de qualquer corte, mudança de
  velocidade, comando ou nova pré-edição, as legendas são recalculadas na hora
  a partir delas. Só um trecho que ainda não entrou em nenhum vídeo vai para
  a transcrição.
- **A correção manual manda:** uma legenda editada à mão deixa de ser
  recalculada até você escolher "Voltar ao automático".

---

## 5. Como o editor "enxerga" o vídeo

Não há rede neural na análise: ela roda na CPU com FFmpeg e NumPy, numa grade
de 0,25 s.

| Sinal | Como é medido | Para quê |
|---|---|---|
| `loudness` | RMS em dB | lutas, explosões, anunciador |
| `transient` | fluxo espectral em 1,5–8 kHz | tiros, headshots, habilidades |
| `motion` | diferença entre quadros | flicks, ação |
| `scene` | diferença de histograma | trocas de câmera |
| `luma` / `sat` | brilho e saturação | cor automática e tela cinza da morte |
| `sharp` | variância do Laplaciano | thumbnails nítidas |
| Regiões do HUD | recortes em resolução maior: atividade, densidade de bordas (texto novo) e fração de vermelho | entradas no kill feed; abates seus no CS2; banner do LoL |
| Tempo morto | pouco som e pouco movimento por 1,5 s ou mais, ou tela cinza | tirar ou acelerar |

Cada modo combina os sinais com pesos próprios (`thausem/profiles.py`). A
curva resultante aparece na timeline, para você ver por que um trecho foi
escolhido.

---

## 6. Revisão da primeira versão: o que foi encontrado e corrigido

| Área | Problema na 1ª versão | Agora |
|---|---|---|
| Web | Sem login. Abria qualquer arquivo do servidor pelo caminho. Envio num pedido só, sem retomada. | Senha, cookie seguro e limite de tentativas. Caminho local desligado por padrão. Envio em partes de 8 MB com retomada. Fila de tarefas e recuperação ao reiniciar. Docker + HTTPS + CI. |
| Durações | Uma faixa por plataforma para qualquer jogo. Sem formatos de vídeo longo. | Formatos por jogo (LoL 8–12 min, frag movie 1–3 min...) e faixas verticais por jogo e por plataforma. |
| Abates | Atividade e vermelho no HUD, sem rounds. | Entradas novas no kill feed, rounds/lutas, rótulos 2K–ACE, no máximo 5 por round no CS2, marcadores sempre incluídos. |
| Corte | Janela fixa em volta dos picos. | Contexto por jogo, aceleração e corte seco entre abates, bordas sem tempo morto e no vale do áudio, duração exata mesmo perto da duração do vídeo. |
| Câmera lenta | `setpts` simples (quadros repetidos, "travado"). | Rampas suaves e mistura ou fluxo óptico. Quadros e amostras exatos em toda a linha do tempo. |
| Cor | `eq` com contraste que também saturava. Nitidez antes da escala. Sem tags de cor e sem HDR. | Níveis/gama/contraste só na luminância, nitidez na resolução final, LUT, BT.709 marcado, HDR convertido. Prévia no navegador próxima do resultado final. |
| Exportação | GOP de 2 s, sem B-frames definidos e sem teto de bitrate. AAC 192 kbps. | Especificação de upload do YouTube (GOP de meio segundo, 2 B-frames, tabela de bitrate, AAC 384 kbps). NVENC/QSV automáticos. |
| Áudio | Só a 1ª faixa. Limitador por amostra (não pegava pico entre amostras). | Todas as faixas, com papel e microfone num canal só corrigido. Cadeia de voz, ducking sob voz e jogo, efeitos. Pico verdadeiro medido no arquivo final. |
| Publicação | Nada. | Legendas, thumbnails, títulos, capítulos, hashtags e capas. |
| Ultrawide/vertical | Ultrawide e 4:3 com barras pretas. Vertical só com recorte ou fundo desfocado. | Ultrawide mantido até 2,4:1, 4:3 com fundo desfocado. Vertical com recorte, fundo desfocado ou facecam, e kill feed no CS2. |

### 6.1 Correções feitas a partir dos testes desta revisão

- **Duração perto da do vídeo.** Pedindo 50 s de um vídeo de 66 s, a edição
  saía com 42 s, porque os trechos acelerados e os cortes secos continuavam.
  Agora, quando as bordas já estão no limite, os acelerados voltam ao normal e
  os cortes são fechados, os menores primeiro.
- **Mais de 5 abates num round do CS2.** Seis abates seguidos viravam "ACE",
  o que é impossível num 5 contra 5. Agora o 6º abate abre um round novo.
- **2K dividido em dois.** Ficar parado segurando um ângulo por 6 s quebrava
  o round. No CS2, agora só 12 s parado quebram (o freeze time entre rounds
  tem 15–20 s).
- **Batida adiantada.** As batidas da música saíam ~70 ms adiantadas, porque o
  ataque só aparece no fim da janela de análise. Agora isso é compensado e o
  erro fica em ~3 ms (menos de meio quadro).
- **Pico depois do AAC.** Com transientes muito secos, o pico verdadeiro
  chegava a -0,5 dBTP depois da codificação. Agora o teto do limitador é
  -1,9 dBFS, o pico é conferido no arquivo final e o áudio é refeito se
  passar de -1 dBTP.
- **Pré-editar sem marcadores.** A opção era ignorada por um erro de
  precedência no servidor. Corrigido.
- **Setas do teclado.** Andavam 1/30 s mesmo em vídeo de 60 fps. Agora andam
  um quadro da gravação.
- **Docker.** A imagem do Ubuntu 24.04 já tem um usuário com UID 1000, o que
  quebrava a criação do usuário do app. Agora a imagem trata isso. Os modelos
  de fala ficam num volume e não são baixados de novo a cada atualização.

### 4.8 Pedido inicial

Um editor profissional começa pelo briefing: o que o cliente quer antes de
abrir a timeline. Na tela de envio, a pessoa escreve o pedido em qualquer modo,
e ele vira três coisas:

- **Opções da pré-edição:** duração ("vídeo de 8 minutos", "um vídeo curto"),
  formato ("frag movie"), quantos cortes verticais e de quantos segundos,
  plataformas, compilado de 1 min+ e legendas.
- **Como escolher os lances:** só os grandes ("só as teamfights" = lutas com 2+
  abates; "só os aces e 4Ks" = a partir de 4), a ordem ("guarda o melhor pro
  final" = crescendo), a abertura com o melhor lance, o ritmo ("direto ao
  ponto" diminui o contexto em volta de cada lance; "com mais contexto"
  aumenta) e se entra câmera lenta automática. Se não houver lances grandes o
  bastante para a duração, o vídeo fica mais curto e o editor avisa, em vez de
  completar com lances fracos.
- **Comandos depois da pré-edição:** qualquer comando da barra ("mais
  contraste", "estilo trailer", "exporta em 1080p").

O vocabulário muda por modo (teamfight, penta e Barão no LoL; ACE, 4K e clutch
no CS2). O que não é detectado (Barão, dragão, torres, clutch, headshot,
bomba) recebe um aviso honesto, com a saída: marcar o momento com **M**. O
formulário mostra o que foi entendido enquanto a pessoa escreve, e o pedido
fica salvo no projeto para refazer a pré-edição depois.

---

## 7. Como foi verificado

- **Testes automáticos** (Python 3.12 e 3.13) com vídeos sintéticos de
  abates em tempos conhecidos:
  - **análise:** detecção de todos os abates; rounds 2K/3K e o limite de 5;
  - **corte:** duração exata em todos os modos e durações; faixas verticais
    por jogo e plataforma; tela cinza do LoL fora do corte;
  - **música e textos:** batidas com erro menor que meio quadro; capítulos
    válidos; legendas acompanhando cortes e câmera lenta;
  - **render real:** 640×360 e 1080×1920, H.264 High, BT.709, duração ±0,1 s,
    -14 LUFS ±1 e pico ≤ -1 dBTP, *faststart*;
  - **API completa:** login, envio com retomada (409), edição validada,
    exportação e download;
  - **ferramentas de edição:** congelar, limites de cada transição, volume por
    clipe, emendas sem estalo, textos (estilos e animações), efeitos colocados à
    mão, logo dentro da área segura; uma exportação com tudo junto sai com a
    duração exata, áudio e vídeo do mesmo tamanho, abre do preto e mostra o
    logo no canto certo.
  - **comandos sem IA:** mais de cem frases (todas as do README, reclamações,
    estilos, ritmo e erros de digitação) viram as operações certas; cada
    operação muda o projeto como esperado; tirar as partes paradas mantém o
    abate com respiro e leva os textos junto; o Claude é testado com um cliente
    simulado, sem rede;
  - **emendas:** cada estilo só mexe em cortes de verdade; um corte novo segue o
    estilo e um corte seco escolhido à mão fica; o som não tem buraco nem
    estalo no corte; todas as transições exportam com a duração exata;
  - **pedido inicial:** pedidos de LoL, CS2 e Livre viram as opções certas;
    "só os 3K" deixa só o 3K do vídeo de teste no corte; um envio com pedido
    sai sem cortes verticais quando pedido, com os comandos aplicados, e
    "Refazer com este pedido" troca o pedido salvo;
  - **legendas automáticas:** começam sozinhas depois da análise, acompanham
    um corte sem transcrever de novo, não são sobrescritas por uma cópia
    atrasada do navegador, respeitam a correção à mão e trocam de idioma
    (transcrição simulada).
- **Legendas com fala em português:** um vídeo de teste com narração
  sintética (voz pt-BR do Piper) misturada ao som do jogo, transcrito com o
  modelo `small`. As frases saíram reconhecíveis, com erros em palavras que a
  voz sintética pronuncia mal. Depois do comando "tira os primeiros 2
  segundos", todas as legendas se adiantaram 2 s, sem nova transcrição.
- **Interface no navegador (Playwright):** envio, análise, edição, cor,
  verticais, legendas, publicação e exportação, sem erros no console. No
  layout de celular também. Na barra de comandos: um comando duplo, Ctrl+Z
  voltando tudo, legendas seguindo um corte, frase não entendida, histórico
  com ↑, e uma legenda corrigida à mão marcada como editada. No pedido
  inicial: a lista do que foi entendido, os campos do formulário mudando
  junto (e voltando quando a parte do texto é apagada), o resultado mostrado
  ao abrir o editor, o pedido refazendo a pré-edição, e as sugestões clicáveis
  quando um comando não é entendido.
- **Prévia contra o vídeo final:** cada uma das 18 transições foi comparada com
  o render no mesmo instante. Direção, forma e cor batem.
- **Tela nova:** as abas, a seleção, o corte, as mídias, a narração (microfone
  simulado) e as versões foram usadas em 1440, 1200, 1024 e 390 px de largura,
  sem erros nem rolagem lateral.
- **Claude:** conexão, chave recusada, pedido livre aplicado, frase simples
  resolvida no editor e volta ao entendedor local num erro, contra um servidor
  que imita a API.
- **Imagem Docker:** fluxo completo dentro do container e atrás do Caddy com
  HTTPS:
  - análise de um vídeo de 90 s (640×360) em ~9 s;
  - exportação do YouTube (720p) e do TikTok em -14,0 LUFS / -1,5 dBTP;
  - cookie de sessão seguro.

## 8. Limitações conhecidas

- **Só vídeos sintéticos.** Os testes usam vídeos sintéticos, não partidas
  reais de LoL/CS2. Os limiares podem precisar de ajuste fino com gravações
  de verdade.
- **HUD padrão.** As regiões do HUD supõem a interface padrão (16:9 ou
  ultrawide com o HUD preso às bordas). HUD reduzido, escala diferente ou modo
  replay/espectador exigem ajuste em `profiles.py`. Sem kill feed detectável,
  a edição usa só áudio e movimento, e o editor avisa.
- **Rounds e lutas por estimativa.** São inferidos pelo tempo entre abates e
  pelo tempo parado, sem ler o placar. Um round muito longo pode ser dividido.
- **Prévia dos efeitos sonoros.** Os colocados à mão tocam na prévia; os
  automáticos, só no arquivo exportado.
- **Prévia de cor aproximada.** A prévia no navegador é aproximada, e a LUT não
  aparece na prévia ao vivo. Use **E** (quadro exato) para ver o resultado
  final. O Safari não aplica filtros no canvas, então lá a prévia sai sem cor.
- **Render na CPU.** Funciona, mas é mais lento que com NVENC. As legendas na
  CPU levam mais ou menos o tempo da fala transcrita com `small` (o modelo,
  ~460 MB, é baixado no primeiro uso).
- **Legendas não testadas com voz humana.** O teste com fala usou voz
  sintética. Gírias, nomes de jogadores e várias pessoas falando ao mesmo
  tempo no Discord podem sair com erros; a correção é feita à mão na aba
  Legendas.
- **Comandos.** O entendedor local cobre os pedidos testados e variações
  próximas; uma frase muito diferente pode não ser entendida (aí aparecem
  sugestões). Cor e som valem para o projeto inteiro, não para um corte só.
- **Pedido inicial.** Barão, dragão, torres, clutch, headshot e bomba não são
  detectados: o pedido avisa e o momento precisa ser marcado com **M**.
  "Teamfight" é lido como lance com 2 ou mais abates no kill feed.
- **Claude.** Não testado contra a API de verdade (sem credencial neste
  ambiente), só contra um servidor que a imita.
- **Fora do editor.** Vídeo por cima de vídeo (só imagens), tocar de trás para
  frente e keyframes livres.

---

## Fontes

**Algoritmos e retenção**
- [Metricool: How social media algorithms work, 2026 ranking signals](https://metricool.com/social-media-algorithm)
- [vidIQ: How the YouTube algorithm works in 2026](https://vidiq.com/blog/post/youtube-algorithm/)
- [Hootsuite: TikTok algorithm](https://blog.hootsuite.com/tikTok-algorithm/)
- [Digital Applied: How social media algorithms work (2026)](https://www.digitalapplied.com/blog/how-social-media-algorithms-work-2026)

**Durações (gaming, LoL, CS2)**
- [Clypse: Best TikTok gaming clip length 2026](https://clypse.ai/blog/best-tiktok-gaming-clip-length-2026)
- [Clypse: Complete guide to short-form video for gamers 2026](https://clypse.ai/blog/complete-guide-short-form-video-gamers-2026)
- [OpusClip: Best time to post gaming content on YouTube](https://www.opus.pro/research/best-time-gaming-youtube)
- [Killcam.gg: How to make a CS2 frag movie](https://killcam.gg/guides/how-to-make-a-cs2-frag-movie)
- [Eklipse: Counter-Strike 2 highlights](https://eklipse.gg/use-case/counter-strike-2-highlights)
- [AutoClip: How to clip CS2 highlights](https://autoclip.dev/blog/how-to-clip-cs2-highlights)
- [AutoClip: How to clip League of Legends highlights](https://autoclip.dev/blog/how-to-clip-league-of-legends-highlights)
- [Let's Play Index: League of Clips](https://www.letsplayindex.com/channels/2755181-league-of-clips)
- [Noodle Tomato: League of Legends montages](https://www.noodletomato.com/niches/competitive-gaming/league-of-legends-montages)
- [Estudo sobre vídeos de highlights da LCK (ScholarSpace, Univ. do Havaí)](https://scholarspace.manoa.hawaii.edu/server/api/core/bitstreams/2a59e99e-bf8f-4dd2-ba3c-1a578c753816/content)
- [InstantViews: YouTube video length by niche](https://instantviews.net/ultimate-youtube-video-length-guide-for-different-niches)
- [YTShark: Ideal YouTube video length](https://ytshark.com/ideal-youtube-video-length/)

**Plataformas e formatos**
- [Buffer: How long should Instagram Reels be](https://buffer.com/resources/instagram-reels-length)
- [Descript: How long can YouTube Shorts be](https://www.descript.com/blog/article/how-long-can-youtube-shorts-be)
- [Piktochart: How long should YouTube Shorts be in 2026](https://piktochart.com/blog/how-long-youtube-shorts/)
- [Toptal: YouTube Shorts length](https://www.toptal.com/creator/post/youtube-shorts-length)
- [Toptal: TikTok Creator Rewards Program](https://www.toptal.com/creator/post/how-to-join-the-tiktok-creator-rewards-program)
- [Buffer: TikTok Creativity Program](https://buffer.com/resources/tiktok-creativity-program/)
- [Kapwing: Social media video aspect ratios and sizes](https://www.kapwing.com/resources/social-media-video-aspect-ratios-and-sizes-the-2025-guide/)

**Especificações técnicas**
- [YouTube: configurações de codificação recomendadas para upload](https://support.google.com/youtube/answer/1722171)
- [YouTube: capítulos](https://support.google.com/youtube/answer/9884579)
- [Fora Soft: LUFS targets per platform 2026](https://www.forasoft.com/learn/audio-for-video/articles-audio/lufs-targets-per-platform-2026)
- [OpenClip: Loudness standard](https://openclip.app/learn/loudness-standard)

**Legendas**
- [OpusClip: Why viral TikToks use captions](https://www.opus.pro/blog/why-viral-tiktoks-use-captions)
- [3Play Media: Studies find captions improve engagement](https://3playmedia.com/blog/studies-find-captions-improve-engagement)
