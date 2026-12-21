"""Entende comandos em português (sem internet) e devolve operações de commands.py.

    "deixa o vídeo com 3 minutos e aumenta o contraste"
    "câmera lenta nos abates, flash em todos os cortes"
    "tira os primeiros 5 segundos"   "coloca o texto 'ACE' no começo"
    "legenda em português"           "no tiktok, fundo desfocado"

O texto é dividido em partes (vírgula, "e", "depois", "também"); cada parte vira
zero ou mais operações. Uma parte sem verbo herda o verbo da anterior
("aumenta o contraste e a saturação"). O que não for entendido volta em
`unknown`, com sugestões de frases parecidas (`suggest`).

Também entende reclamações ("tá escuro", "a música tá abafando a voz", "o meio
tá arrastado"), estilos ("cara de trailer", "mais dinâmico", "sem firula") e
escrita informal: abreviações (vc, q, mt), letras repetidas ("maaais") e erros
de digitação ("contrate" → contraste). Tudo roda no próprio computador.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Texto
# ---------------------------------------------------------------------------


def strip_accents(s: str) -> str:
    """Tira acentos mantendo o tamanho (cada letra vira uma letra)."""
    out = []
    for ch in s:
        d = unicodedata.normalize("NFD", ch)
        out.append(d[0] if d and d[0].isascii() else ch)
    return "".join(out)


QUOTE_RE = re.compile(r"[\"“”«»]([^\"“”«»]{1,200})[\"“”«»]|(?<![\w])'([^']{1,200})'(?![\w])")

_NUM_WORDS = {
    "zero": 0, "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5, "seis": 6,
    "sete": 7, "oito": 8, "nove": 9, "dez": 10, "onze": 11, "doze": 12, "treze": 13, "quatorze": 14,
    "catorze": 14, "quinze": 15, "dezesseis": 16, "dezasseis": 16, "dezessete": 17, "dezoito": 18,
    "dezenove": 19, "vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50, "sessenta": 60,
    "setenta": 70, "oitenta": 80, "noventa": 90, "cem": 100, "meio": 0.5, "meia": 0.5,
}
_UNITS_W = "um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove"
_TENS_W = "vinte|trinta|quarenta|cinquenta"
NUM = (rf"(?:\d+(?:\.\d+)?|(?:{_TENS_W})(?: e (?:{_UNITS_W}))?|"
       r"zero|um|uma|dois|duas|tres|quatro|cinco|seis|sete|oito|nove|dez|onze|doze|treze|quatorze|catorze|"
       r"quinze|dezesseis|dezasseis|dezessete|dezoito|dezenove|sessenta|setenta|oitenta|noventa|cem)")
U_H = r"(?:h|hr|hrs|hora|horas)"
U_M = r"(?:m|min|mins|minuto|minutos)"
U_S = r"(?:s|seg|segs|segundo|segundos)"
UNIT = rf"(?:{U_H}|{U_M}|{U_S})"


def num_value(tok: str) -> float | None:
    tok = tok.strip()
    try:
        return float(tok)
    except ValueError:
        pass
    m = re.fullmatch(rf"({_TENS_W}) e ({_UNITS_W})", tok)
    if m:
        return _NUM_WORDS[m.group(1)] + _NUM_WORDS[m.group(2)]
    return _NUM_WORDS.get(tok)


def unit_secs(u: str | None) -> float:
    if not u:
        return 1.0
    if re.fullmatch(U_H, u):
        return 3600.0
    if re.fullmatch(U_M, u):
        return 60.0
    return 1.0


CLOCK_RE = re.compile(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\b")
DUR_RE = re.compile(rf"\b({NUM})\s*({UNIT})\b(?:\s*(?:e\s+)?(meio|meia|{NUM})(?:\s*({UNIT}))?\b)?")
HALF_RE = re.compile(r"\b(meio minuto|meia hora|meio segundo)\b")


@dataclass
class Time:
    secs: float
    start: int
    end: int


def find_times(n: str) -> list[Time]:
    out: list[Time] = []
    taken: list[tuple[int, int]] = []

    def free(a: int, b: int) -> bool:
        return all(b <= x or a >= y for x, y in taken)

    for m in CLOCK_RE.finditer(n):
        a, b, c = m.group(1), m.group(2), m.group(3)
        secs = int(a) * 3600 + int(b) * 60 + int(c) if c else int(a) * 60 + int(b)
        out.append(Time(float(secs), m.start(), m.end()))
        taken.append((m.start(), m.end()))
    for m in HALF_RE.finditer(n):
        if free(m.start(), m.end()):
            out.append(Time({"meio minuto": 30.0, "meia hora": 1800.0, "meio segundo": 0.5}[m.group(1)],
                            m.start(), m.end()))
            taken.append((m.start(), m.end()))
    for m in DUR_RE.finditer(n):
        if not free(m.start(), m.end()):
            continue
        v = num_value(m.group(1))
        if v is None:
            continue
        u = unit_secs(m.group(2))
        secs = v * u
        end = m.end()
        if m.group(3):
            v2 = num_value(m.group(3))
            if v2 is None:
                end = m.start(3) - 1
            elif m.group(3) in ("meio", "meia"):
                secs += 0.5 * u
            else:
                u2 = unit_secs(m.group(4)) if m.group(4) else (1.0 if u == 60 else 60.0 if u == 3600 else None)
                if u2 is None or u2 >= u:      # "5 segundos e 2 ..." não é um tempo composto
                    end = m.start(3)
                    while end > m.start() and n[end - 1] in " e":
                        end -= 1
                else:
                    secs += v2 * u2
        out.append(Time(secs, m.start(), end))
        taken.append((m.start(), end))
    out.sort(key=lambda t: t.start)
    return out


_CLK = r"\d{1,2}:\d{2}(?::\d{2})?"
RANGE_RE = re.compile(rf"\b(?:de|do|da|desde|entre)\s+(?:o\s+|os\s+)?({_CLK}|{NUM})\s*({UNIT})?"
                      rf"\s+(?:a|ao|ate|e|para)\s+(?:o\s+|os\s+)?({_CLK}|{NUM})\s*({UNIT})?\b")


def _tok_secs(tok: str, unit: str | None, other_unit: str | None) -> float | None:
    m = CLOCK_RE.fullmatch(tok)
    if m:
        a, b, c = m.group(1), m.group(2), m.group(3)
        return float(int(a) * 3600 + int(b) * 60 + int(c) if c else int(a) * 60 + int(b))
    v = num_value(tok)
    if v is None:
        return None
    return v * unit_secs(unit or other_unit)


def find_range(n: str) -> tuple[float, float, int, int] | None:
    m = RANGE_RE.search(n)
    if not m:
        return None
    a = _tok_secs(m.group(1), m.group(2), m.group(4))
    b = _tok_secs(m.group(3), m.group(4), m.group(2))
    if a is None or b is None:
        return None
    if not (m.group(2) or m.group(4) or ":" in m.group(1) + m.group(3)):
        return None          # "de 2 a 3" sem unidade: não é um trecho de tempo
    return a, b, m.start(), m.end()


# ---------------------------------------------------------------------------
# Divisão em partes
# ---------------------------------------------------------------------------

SEP_RE = re.compile(r"\s*(?:[;!?\n]|(?<!\d)[.,](?!\d)|\be depois\b|\bdepois\b|\be tambem\b|\btambem\b|\balem disso\b|"
                    r"\be ainda\b|\be\b)\s*")
PROTECT_RE = re.compile(r"\bpreto e branco\b|\bcorte e cola\b|\bentre\s+\S+\s+e\s+\S+(?:\s+\S+)?")


def split_parts(n: str, protected: list[tuple[int, int]]) -> list[tuple[int, int]]:
    spans = list(protected)
    spans += [(m.start(), m.end()) for m in PROTECT_RE.finditer(n)]
    for t in find_times(n):
        spans.append((t.start, t.end))
    r = find_range(n)
    while r:
        spans.append((r[2], r[3]))
        sub = find_range(n[r[3]:])
        r = (sub[0], sub[1], sub[2] + r[3], sub[3] + r[3]) if sub else None
    cuts = []
    for m in SEP_RE.finditer(n):
        if any(m.start() < b and m.end() > a for a, b in spans):
            continue
        cuts.append((m.start(), m.end()))
    parts = []
    pos = 0
    for a, b in cuts:
        if a > pos:
            parts.append((pos, a))
        pos = b
    if pos < len(n):
        parts.append((pos, len(n)))
    return [(a, b) for a, b in parts if n[a:b].strip()]


# ---------------------------------------------------------------------------
# Palavras-chave
# ---------------------------------------------------------------------------

def has(pat: str, s: str) -> bool:
    return re.search(pat, s) is not None


VERB = (r"\b(aumenta\w*|diminu\w*|reduz\w*|abaix\w*|baixa\w*|sobe|suba|subir|tira|tire|tirar|retir\w*|remov\w*|"
        r"apag\w*|delet\w*|exclu\w*|coloc\w*|bota\w*|bote|poe|ponha|por|adicion\w*|insir\w*|inser\w*|inclu\w*|"
        r"aplic\w*|liga|ligue|ligar|ativ\w*|desliga\w*|desativ\w*|deixa|deixe|deixar|muda|mude|mudar|troca\w*|"
        r"troque|faz|faca|fazer|gera|gere|gerar|cria|crie|criar|corta|corte|cortar|acelera\w*|ajust\w*|"
        r"melhor[ae]\w*|escrev\w*|congel\w*|sincroniz\w*|exporta\w*|renderiz\w*|divid\w*|separ\w*|zera\w*|"
        r"quero|queria|usa|use|usar|encurt\w*|estic\w*|alonga\w*|refaz\w*|refaca|corrig\w*|limpa\w*|"
        r"esconde\w*|mostra\w*|legend\w*)\b")
OFF = r"\b(tira|tire|tirar|retir\w*|remov\w*|apag\w*|delet\w*|exclu\w*|sem|desliga\w*|desativ\w*|zera\w*|nenhum\w*|nao quero|cancel\w*|esconde\w*)\b"
DEC = r"\b(diminu\w*|reduz\w*|abaix\w*|baix[ao]|menos|menor|suaviz\w*|atenu\w*|mais fraco|mais fraca|mais leve|mais suave)\b"
INC = r"\b(aumenta\w*|mais|maior|sobe|suba|subir|eleva\w*|intensific\w*|reforc\w*|realc\w*|acentu\w*|forte|mais alto|mais alta)\b"
ON = (r"\b(coloc\w*|bota\w*|bote|poe|ponha|por|adicion\w*|insir\w*|inser\w*|inclu\w*|aplic\w*|liga|ligue|ligar|"
      r"ativ\w*|gera|gere|gerar|cria|crie|criar|faz|faca|fazer|quero|usa|use|usar|mostra\w*)\b")


def action_of(s: str) -> str | None:
    soft_off = has(r"\b(tira|tire|tirar)\s+(um|uns)\s+(pouco|pouquinho|tanto)\b", s)
    if has(OFF, s) and not soft_off:
        return "off"
    if has(DEC, s) or soft_off:
        return "dec"
    if has(INC, s):
        return "inc"
    if has(ON, s):
        return "on"
    return None


def intensity(s: str) -> float | None:
    if has(r"\b(muito|bem mais|muito mais|bastante|demais|exagerad\w*|bem)\b", s):
        return 2.0
    if has(r"\b(pouco|pouquinho|levemente|leve|ligeiramente|sutil\w*|um tico)\b", s):
        return 0.5
    return None


ORD = {"primeiro": 1, "primeira": 1, "segundo": 2, "segunda": 2, "terceiro": 3, "terceira": 3, "quarto": 4,
       "quarta": 4, "quinto": 5, "quinta": 5, "sexto": 6, "sexta": 6, "setimo": 7, "setima": 7, "oitavo": 8,
       "oitava": 8, "nono": 9, "nona": 9, "decimo": 10, "decima": 10, "ultimo": -1, "ultima": -1,
       "penultimo": -2, "penultima": -2}
ORD_RE = r"(primeir[oa]|segund[oa]|terceir[oa]|quart[oa]|quint[oa]|sext[oa]|setim[oa]|oitav[oa]|non[oa]|decim[oa]|ultim[oa]|penultim[oa])"
KILL_W = r"(abates?|kills?|frags?|eliminac\w*|matadas?|abatidos?)"
CLIP_W = r"(clipes?|trechos?|partes?|pedacos?|cenas?|lances?|jogadas?|momentos?)"


def where_of(s: str) -> tuple[str | None, int | None]:
    m = re.search(rf"\b{ORD_RE}\s+{KILL_W}", s)
    if m:
        return "kills", ORD[m.group(1)]
    m = re.search(rf"\b{ORD_RE}\s+{CLIP_W}|\b(?:clipe|trecho)\s+(?:numero\s+)?(\d+)(?![.\dx%])\b|\b(\d+)[oº]?\s+clipe\b", s)
    if m:
        k = ORD.get(m.group(1) or "") or int(m.group(2) or m.group(3) or 1)
        return "index", k
    m = re.search(r"\b(\d+|dois|duas|tres|quatro|cinco)\s+melhores\b", s)
    if m:
        return "best", int(num_value(m.group(1)) or 1)
    if has(r"\b(aqui|agora|nesse|neste|nessa|nesta|esse|este|essa|esta|desse|deste|dessa|desta|atual|no cursor|"
           r"onde (?:esta|estou|eu estou)|selecionad\w*|ai)\b", s):
        return "cursor", None
    if has(rf"\b{KILL_W}\b|\b(cada abate|quando eu mato|quando mato)\b", s):
        return "kills", None
    if has(r"\b(melhor(?:es)?\s+(?:lance|momento|jogada|parte|trecho|kill|abate)s?|climax|\bace\b|penta\w*|quadra\w*|"
           r"clutch|jogadaca|lance principal|momento principal|o melhor)\b", s):
        return "best", None
    if has(r"\b(comeco|inicio|abertura|comecar|primeiros|primeiras)\b", s):
        return "start", None
    if has(r"\b(final|fim|encerramento|terminar|termino|ultimos|ultimas|acabar)\b", s):
        return "end", None
    if has(r"\b(todos|todas|tudo|inteiro|inteira|cada|geral|completo|completa)\b", s):
        return "all", None
    return None, None


def scope_of(s: str) -> tuple[str | None, str | None]:
    plat = None
    if has(r"\btik ?tok\b", s):
        plat = "tiktok60" if has(r"\b(1 min(uto)?\+|monetiz\w*|recompensa\w*)\b", s) else "tiktok"
    elif has(r"\b(reels?|instagram|insta)\b", s):
        plat = "reels"
    elif has(r"\b(youtube shorts|nos shorts|no shorts|do shorts|dos shorts|os shorts|o shorts)\b", s):
        plat = "shorts"
    if plat:
        return "shorts", plat
    if has(r"\b(todos os videos|em tudo|nos dois|em ambos|principal e (?:os )?cortes|em todos os videos)\b", s):
        return "all", None
    if has(r"\b(cortes? verticais|verticais|vertical|cortes curtos|videos curtos|todos os cortes verticais|"
           r"nos cortes(?! entre))\b", s):
        return "shorts", None
    if has(r"\b(video principal|principal|video longo|youtube)\b", s):
        return "main", None
    return None, None


# ---------------------------------------------------------------------------
# Escrita informal: abreviações, letras repetidas e erros de digitação
# ---------------------------------------------------------------------------

ABBREV = {
    "vc": "voce", "vcs": "voces", "q": "que", "pq": "porque", "tb": "tambem", "tbm": "tambem", "mt": "muito",
    "mto": "muito", "mta": "muita", "mts": "muitos", "td": "tudo", "tds": "todos", "dps": "depois", "msm": "mesmo",
    "naum": "nao", "n": "nao", "nn": "nao", "eh": "e", "tah": "ta", "to": "estou", "vid": "video", "vids": "videos",
    "leg": "legenda", "legs": "legendas", "transi": "transicao", "sat": "saturacao", "cam": "camera",
    "c/": "com", "s/": "sem", "p/": "para", "pro": "para o", "pra": "para", "pras": "para as", "pros": "para os",
    "musik": "musica", "efx": "efeitos", "fx": "efeitos", "sfx": "efeitos sonoros", "slowmotion": "camera lenta",
    "slow-motion": "camera lenta", "slowmo": "camera lenta", "tt": "tiktok", "ig": "instagram", "yt": "youtube",
}
FILLER_RE = re.compile(r"\b(por favor|porfavor|porfa|pfv|pfvr|pf|pls|please|obrigad[oa]|valeu|vlw|tipo assim|"
                       r"sei la|ne)\b")

# Palavras que o editor conhece: alvo da correção de erros de digitação
FIX_WORDS = """
contraste saturacao brilho nitidez temperatura vibrancia exposicao cores imagem musica trilha microfone volume
audio legenda legendas portugues ingles espanhol camera lenta abate abates kills corte cortes clipe clipes trecho
trechos transicao transicoes flash dissolve dissolver escurecer escurece zoom congela congelar acelera acelerar
velocidade texto textos titulo gancho efeito efeitos whoosh impacto enquadramento fundo desfocado facecam tiktok
reels shorts instagram youtube principal vertical verticais comeco inicio final primeiros ultimos primeiras ultimas
melhores momentos jogadas jogada minutos segundos duracao video videos exporta exportar resolucao qualidade logo
encerramento montagem highlights resumo partida desfaz desfazer refaz aumenta aumentar diminui diminuir coloca
colocar tira tirar deixa deixar remove remover apaga apagar adiciona adicionar corta cortar divide dividir mais
menos muito pouco escuro escura claro clara quente frio fria baixo baixa alto alta arrastado arrastada parado
parada lento corrido corrida rapido rapida devagar cansativo cansativa chato chata trailer epico epica
cinematografico dinamico dinamica calmo calma profissional retro vintage sombrio sombria engracado engracada
estourado estourada apagado apagada lavado lavada saturado saturada chiado ruido abafando abafada sincroniza
batida ritmo inscreva preto branco metade dobro automatica original vibrante neutra suave compressor narracao
emocionante frenetico minimalista caprichado enrolado enrolada monotono tedioso ficou estilo
emenda emendas brusco bruscos chicote replay esconde esconder minimapa espelha espelhar versao persiana cortina
""".split()
_FIX_SET = set(FIX_WORDS)


def _module_words(module: str = __name__) -> tuple[set[str], tuple[str, ...]]:
    """Palavras e radicais que aparecem nas regras (para não "corrigir" o que já é entendido)."""
    import inspect
    import sys
    src = strip_accents(inspect.getsource(sys.modules[module]).lower())
    src = re.sub(r'"""[\s\S]*?"""', " ", src)              # textos de explicação e a lista FIX_WORDS
    src = re.sub(r"#[^\n]*", " ", src)                      # comentários (têm exemplos com erros)
    src = re.sub(r'small_words = set\("""[\s\S]*?"""', " ", src)
    src = re.sub(r"\bABBREV = \{[\s\S]*?\n\}", " ", src)    # as abreviações têm a forma errada também
    stems = tuple(sorted({m for m in re.findall(r"([a-z]{4,})\\w\*", src)}, key=len, reverse=True))
    return set(re.findall(r"[a-z]{2,}", src)), stems


_KNOWN: tuple[set[str], tuple[str, ...]] | None = None
_KNOWN_ALL: tuple[set[str], tuple[str, ...]] | None = None


def _dist(a: str, b: str, limit: int) -> int:
    """Distância de edição (com troca de duas letras vizinhas), parando cedo acima de `limit`."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2: list[int] = []
    prev = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > limit:
            return limit + 1
        prev2, prev = prev, cur
    return prev[-1]


def _fix_word(w: str) -> str | None:
    global _KNOWN
    if _KNOWN is None:
        _KNOWN = _module_words()
    words, stems = _KNOWN
    if len(w) < 4 or not w.isalpha() or w in _FIX_SET or w in words or w.startswith(stems):
        return None
    limit = 1 if len(w) < 8 else 2
    best, best_d, tie = None, limit + 1, False
    for cand in FIX_WORDS:
        if cand[0] != w[0]:
            continue
        d = _dist(w, cand, limit)
        if d < best_d:
            best, best_d, tie = cand, d, False
        elif d == best_d and cand != best:
            tie = True
    return best if best and best_d <= limit and not tie else None


# Palavras comuns que não mudam o pedido: não contam como "não entendidas"
SMALL_WORDS = set("""
voce voces estou esta esse essa isso este nesse nessa neste nesta aquele aquela aqui agora entao assim tambem ainda
apenas favor queria quero gostaria poderia pode podia preciso gente cara mano minha minhas meus nosso nossa seus suas
todo toda todos todas cada mesmo mesma coisa coisas negocio parte partes hora vezes outro outra outros outras algum
alguma alguns algumas nada bastante bem super hiper demais pouquinho pouquinha tantinho fica ficar ficando ficasse
fazer faca fazendo faria muda mudar mudando troca trocar aplica aplicar bota botar poe por ponha usa usar vamos
sobre dentro depois antes durante entre onde qual quais como tudo quase logo mais menos melhor melhorar melhora
fique fiquem deixe deixei clima nick teamfight teamfights
""".split())

# Exceções e condições ("menos no último", "quando ninguém fala"): as regras não sabem seguir isso
NUANCE_RE = re.compile(r"\b(?:exceto|a nao ser|menos (?:n[oa]s? |em |d[oa]s? |quando )\w+(?: \w+)?|so quando \w+(?: \w+)?|"
                       r"(?:quando|enquanto|sempre que|toda vez que) \w+(?: \w+){0,2}|sem mexer \w+(?: \w+)?|"
                       r"(?:mas|porem) (?:sem|nao|so|deixa|mantem)\b(?: \w+){0,2})")


def loose_words(n: str) -> list[str]:
    """Palavras de um trecho já normalizado que nenhuma regra conhece ("documentario", "comeback").

    As regras acham o que reconhecem e pulam o resto; esta lista diz o que foi pulado.
    """
    global _KNOWN_ALL
    if _KNOWN_ALL is None:
        from . import brief
        (w1, s1), (w2, s2) = _module_words(), _module_words(brief.__name__)     # as regras do pedido inicial contam
        _KNOWN_ALL = (w1 | w2, tuple({*s1, *s2}))
    words, stems = _KNOWN_ALL
    out: list[str] = []
    for w in re.findall(r"[a-z]{4,}", n):
        base = w[:-1] if w.endswith("s") else w
        if w in words or base in words or w in _FIX_SET or base in _FIX_SET or w in SMALL_WORDS or w.startswith(stems):
            continue
        if w not in out:
            out.append(w)
    return out


def normalize(n: str) -> tuple[str, list[tuple[str, str]]]:
    """Texto já sem acento → (texto arrumado, [(escrito, entendido)])."""
    fixes: list[tuple[str, str]] = []
    t = FILLER_RE.sub(" ", n)
    t = re.sub(r"([aeiou])\1{2,}", r"\1", t)          # "maaais" -> "mais"
    t = re.sub(r"([^aeiou\d\W])\1{2,}", r"\1\1", t)  # "issssso" -> "isso"

    def word(m: re.Match) -> str:
        w = m.group(0)
        if w in ABBREV:
            return ABBREV[w]
        f = _fix_word(w)
        if f:
            fixes.append((w, f))
            return f
        return w
    t = re.sub(r"[a-z]+(?:/|-[a-z]+)?", word, t)
    t = re.sub(r"\s+", " ", t).strip()
    return t, fixes


# ---------------------------------------------------------------------------
# Regras
# ---------------------------------------------------------------------------

@dataclass
class Clause:
    n: str                 # sem acento, minúsculo
    raw: str               # como foi escrito
    quotes: list[str]
    times: list[Time] = field(default_factory=list)

    @property
    def secs(self) -> float | None:
        return self.times[0].secs if self.times else None


def _first_num(s: str, pat: str = r"(\d+(?:\.\d+)?)") -> float | None:
    m = re.search(pat, s)
    return float(m.group(1)) if m else None


def _speed_val(s: str) -> float | None:
    m = re.search(r"\b(\d+(?:\.\d+)?)\s*x\b", s)
    if m:
        return float(m.group(1))
    m = re.search(r"\b(\d+(?:\.\d+)?)\s*(%|por cento)", s)
    if m:
        return float(m.group(1)) / 100
    if has(r"\bmetade\b", s):
        return 0.5
    if has(r"\b(dobro|duas vezes|2 vezes)\b", s):
        return 2.0
    return None


def _pct(s: str) -> float | None:
    m = re.search(r"\b(\d+(?:\.\d+)?)\s*(%|por cento)", s)
    return float(m.group(1)) if m else None


FREE_TEXT_RE = re.compile(r"\b(?:escrit[oa]|escrevendo|dizendo|falando|com o texto|com a frase|texto|titulo|frase|"
                          r"escreve|gancho)\s*(?:de|:|=)?\s+(.+)$")


def _free_text(c: Clause) -> str | None:
    if c.quotes:
        return c.quotes[0]
    # procura no texto como foi escrito (mesmo tamanho), para manter maiúsculas e acentos
    m = FREE_TEXT_RE.search(strip_accents("".join(ch.lower() if len(ch.lower()) == 1 else ch for ch in c.raw)))
    if m:
        txt = c.raw[m.start(1):].strip()
    else:
        m = FREE_TEXT_RE.search(c.n)
        if not m:
            return None
        txt = c.n[m.start(1):].strip()
    # corta onde começa o "quando/onde" ("... no começo", "... por 3 segundos")
    cut = re.search(r"\s+(no|na|nos|nas|em|por|durante|aos|ao|ate|do|da)\s+(comeco|inicio|final|fim|cursor|abertura|"
                    r"\d|meio|melhor|abates?|kills?|todos|cada|cortes?|tiktok|reels|shorts|video)", strip_accents(txt.lower()))
    if cut:
        txt = txt[:cut.start()]
    txt = txt.strip(" .,:;\"'“”")
    return txt or None


# ---------------------------------------------------------------------------
# Reclamações, ritmo e estilos ("tá escuro", "o meio tá arrastado", "cara de trailer")
# ---------------------------------------------------------------------------

# "tá", "ficou", "muito"... sem um pedido ("deixa", "mais") = a pessoa descreve um problema
STATE = (r"\b(ta|tao|esta|estao|ficou|ficaram|fica|parece|achei|acho|meio|muito|demais|bem|bastante|tem|tava|"
         r"estava|super|bem|sempre|um pouco|nao (?:da|consigo|deu|to conseguindo|estou conseguindo))\b")
REQUEST = (r"\b(deixa\w*|deixe|coloc\w*|bota\w*|bote|aumenta\w*|diminu\w*|faz|faca|fazer|quero|queria|ponha|poe|"
           r"mais|menos|reduz\w*|abaix\w*|sobe|suba|escurec\w*|clare\w*|esquent\w*|esfri\w*|torn[ae]\w*|mud[ae]\w*|"
           r"aplic\w*|tira|tire|tirar|corta|corte|cortar|acelera\w*|adicion\w*|gera|gere|cria|crie)\b")
AUDIO_SUBJ = r"\b(som|audio|volume|musica|trilha|voz|microfone|mic|narrac\w*|jogo|tiros?|game|efeitos? sonoros?)\b"
IMG_SUBJ = r"\b(imagem|cor|cores|video|tela|visual|look|ficou|ta|esta|muito)\b"
NOT_IMG = r"\b(logo|texto|titulo|legenda|gancho|fundo desfocado|fundo)\b"


def _complaint(s: str) -> bool:
    return has(STATE, s) and not has(REQUEST, s)


def _v(s: str, base: float | None = None) -> float | None:
    return intensity(s) or base


def r_problem(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    complaint = _complaint(s)
    # --- som ---
    cant_hear = has(r"\bnao (?:da|consigo|deu|to conseguindo|estou conseguindo) (?:pra |para |de )?(?:ouvir|escutar|"
                    r"entender)\b|\bquase nao (?:da|se) (?:pra |para )?(?:ouvir|escutar)\b", s)
    if has(r"\bmusica\b", s) and has(r"\b(abafa\w*|cobr\w*|por cima|encobr\w*|atrapalh\w*|mais alta que|"
                                     r"mais alto que|tampa\w*|engol\w*)\b", s):
        return [{"op": "audio", "param": "music_volume", "action": "dec", "value": _v(s)},
                {"op": "audio", "param": "ducking", "action": "inc", "value": _v(s)}]
    if has(r"\b(voz|eu falando|minha fala|o que eu falo|narrac\w*|microfone|mic)\b", s) and (complaint or cant_hear):
        if cant_hear or has(r"\b(baix[oa]|fraca|fraco|sumi\w*|abafad[oa]|longe|some)\b", s):
            return [{"op": "audio", "param": "voice_volume", "action": "inc", "value": _v(s)},
                    {"op": "audio", "param": "ducking", "action": "inc"}]
        if has(r"\b(alt[oa]|gritando|estour\w*|distorc\w*|forte)\b", s):
            return [{"op": "audio", "param": "voice_volume", "action": "dec", "value": _v(s)},
                    {"op": "audio", "param": "compressor", "action": "inc"}]
    if has(r"\b(musica|trilha)\b", s) and complaint:
        if has(r"\b(alt[oa]|forte|estour\w*)\b", s):
            return [{"op": "audio", "param": "music_volume", "action": "dec", "value": _v(s)}]
        if has(r"\b(baix[oa]|fraca|fraco|sumi\w*|nao aparece)\b", s):
            return [{"op": "audio", "param": "music_volume", "action": "inc", "value": _v(s)}]
    if has(r"\b(som do jogo|audio do jogo|tiros?|jogo)\b", s) and complaint:
        if has(r"\b(alt[oa]|forte|estour\w*)\b", s):
            return [{"op": "audio", "param": "game_volume", "action": "dec", "value": _v(s)}]
        if has(r"\b(baix[oa]|fraco|fraca)\b", s):
            return [{"op": "audio", "param": "game_volume", "action": "inc", "value": _v(s)}]
    if has(r"\b(som|audio|volume)\b", s) and (complaint or cant_hear):
        if cant_hear or has(r"\b(baix[oa]|fraco|fraca|baixinho)\b", s):
            return [{"op": "audio", "param": "loudness", "action": "inc", "value": _v(s)}]
        if has(r"\b(estour\w*|distorc\w*|saturad[oa]|clipando|rasgad[oa]|chiando|picotad[oa])\b", s):
            return [{"op": "audio", "param": "loudness", "action": "dec"},
                    {"op": "audio", "param": "compressor", "action": "inc", "value": _v(s)}]
        if has(r"\b(alt[oa]|forte)\b", s):
            return [{"op": "audio", "param": "loudness", "action": "dec", "value": _v(s)}]
    if has(r"\b(eco|zumbido|barulho de fundo|barulho|chiad\w*|ruid\w*)\b", s) and (complaint or has(r"\btem\b", s)):
        return [{"op": "audio", "param": "voice_enhance", "action": "inc", "value": _v(s)}]
    if has(AUDIO_SUBJ, s):
        return None
    # --- legendas ---
    if has(r"\blegendas?\b", s) and complaint:
        if has(r"\b(atrasad\w*|adiantad\w*|fora de sincronia|dessincroniz\w*|fora do tempo|errad\w*|trocad\w*)\b", s) \
                and not has(r"\b(palavra|escrit\w*|ortografi\w*)\b", s):
            return [{"op": "captions", "action": "on"}]
        return [{"op": "_hint", "text": "Para corrigir uma palavra da legenda, abra a aba Legendas e clique no texto."}]
    # --- final e começo ---
    if has(r"\b(final|fim|termin\w*|acaba\w*)\b", s) and has(r"\b(sec[oa]|abrupt[oa]|do nada|brusc[oa]|de repente|"
                                                            r"sem aviso|cortad[oa])\b", s):
        return [{"op": "end_fade"}]
    if has(r"\bdemora\w* (?:muito )?(?:pra|para|a) (?:comecar|engrenar|ter acao|acontecer|esquentar)\b", s) or \
            (has(r"\b(comeco|inicio|abertura)\b", s) and complaint and
             has(r"\b(fraco|fraca|sem graca|chat[oa]|devagar|lent[oa]|demor\w*|parad[oa]|arrastad[oa]|morn[oa])\b", s)):
        return [{"op": "tighten", "param": "start", "action": "inc", "value": 2.0}]
    # --- abates ---
    if has(r"\bnao (?:da|consigo|deu) (?:pra |para |de )?(?:ver|perceber|entender|acompanhar)\b", s) or \
            (has(rf"\b{KILL_W}\b", s) and has(r"\b(passa\w* (?:muito )?rapid\w*|rapid[oa] demais|muito rapid[oa])\b", s)):
        return [{"op": "slowmo", "where": "kills"}]
    # --- duração ---
    if complaint and not has(NOT_IMG, s):
        if has(r"\b(long[oa]|comprid[oa]|grande|extens[oa]|demorad[oa])\b", s) and \
                not has(r"\b(clipe|trecho|parte)\b", s):
            return [{"op": "duration", "action": "dec", "value": 1.5 if intensity(s) == 2.0 else None, **_scope_base(s)}]
        if has(r"\b(curt[oa]|pequen[oa])\b", s) and not has(r"\b(clipe|trecho|parte)\b", s):
            return [{"op": "duration", "action": "inc", "value": 1.5 if intensity(s) == 2.0 else None, **_scope_base(s)}]
    # --- imagem ---
    if not complaint or has(NOT_IMG, s):
        return None
    if has(r"\bescur[oa]s?\b|\bsem luz\b|\bapagad[oa] demais\b", s):
        return [{"op": "color", "param": "brightness", "action": "inc", "value": _v(s)},
                {"op": "color", "param": "gamma", "action": "inc", "value": _v(s)}]
    if has(r"\b(estourad[oa]|queimad[oa]|clar[oa] demais|muito clar[oa]|claro|clara|superexpost\w*)\b", s):
        return [{"op": "color", "param": "brightness", "action": "dec", "value": _v(s)},
                {"op": "color", "param": "gamma", "action": "dec"}]
    if has(r"\b(lavad[oa]|apagad[oa]|desbotad[oa]|sem cor|sem vida|palid[oa]|cinzent[oa]|sem contraste|opac[oa]|"
           r"sem graca)\b", s):
        return [{"op": "color", "param": "contrast", "action": "inc", "value": _v(s)},
                {"op": "color", "param": "saturation", "action": "inc", "value": _v(s)}]
    if has(r"\b(saturad[oa]|colorid[oa]|exagerad[oa]|neon|berrante)\b", s):
        return [{"op": "color", "param": "saturation", "action": "dec", "value": _v(s)}]
    if has(r"\b(amarelad[oa]|alaranjad[oa]|quente)\b", s):
        return [{"op": "color", "param": "temperature", "action": "dec", "value": _v(s)}]
    if has(r"\b(azulad[oa]|fri[oa])\b", s):
        return [{"op": "color", "param": "temperature", "action": "inc", "value": _v(s)}]
    if has(r"\b(pixelad\w*|quadriculad\w*|granulad\w*|baixa qualidade|qualidade ruim|ruim de ver)\b", s):
        return [{"op": "export_settings", "param": "quality", "text": "maxima"},
                {"op": "color", "param": "sharpen", "action": "inc"}]
    if has(r"\b(embacad[oa]|borrad[oa]|sem nitidez|sem definicao|desfocad[oa]|mole|fora de foco)\b", s):
        return [{"op": "color", "param": "sharpen", "action": "inc", "value": _v(s)}]
    return None


def _scope_base(s: str) -> dict:
    scope, plat = scope_of(s)
    return {**({"scope": scope} if scope else {}), **({"platform": plat} if plat else {})}


SLOW_W = (r"\b(arrastad[oa]|parad[oa]|lent[oa]|devagar|chat[oa]|cansativ[oa]|monoton[oa]|enrolad[oa]|enrola\w*|"
          r"sem ritmo|sem acao|macante|tedios[oa]|morn[oa]|vazi[oa]|sem nada|tempo morto|nada acontece|"
          r"nao acontece nada|sonolent[oa]|demorad[oa]|devagar demais|lerd[oa])\b")
FAST_W = (r"\b(corrid[oa]|rapid[oa] demais|muito rapid[oa]|acelerad[oa] demais|frenetic[oa] demais|nao da tempo|"
          r"picotad[oa]|cortad[oa] demais|muito cortad[oa]|atropelad[oa]|sem respiro|sem respirar)\b")


def _region_of(s: str) -> str:
    if has(r"\b(meio|metade do video|parte do meio|centro)\b", s):
        return "middle"
    if has(r"\b(comeco|inicio|abertura|primeira parte)\b", s):
        return "start"
    if has(r"\b(final|fim|ultima parte|encerramento)\b", s):
        return "end"
    return "all"


def r_pace(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    if has(r"\b(camera lenta|camara lenta|slow|lent[oa] nos|mais lent[oa]|velocidade)\b", s):
        return None
    # "tira as partes paradas", "corta o tempo morto", "tira o que é chato"
    if has(r"\b(tira\w*|corta\w*|remov\w*|apaga\w*|elimin\w*|enxug\w*|limpa\w*)\b", s) and \
            has(r"\b(partes? (?:parad|chat|lent|arrastad|mort|vazi|sem acao)\w*|tempo morto|enrolac\w*|enrolacao|"
                r"momentos? (?:parad|mort|vazi)\w*|o que (?:e|for|ta) (?:chato|parado)|gordura|encheca\w* de linguica|"
                r"silencio\w*|partes? sem nada)\b", s):
        return [{"op": "tighten", "param": _region_of(s), "action": "inc", "value": 2.0 if has(r"\btod[oa]s?\b", s) else
                 _v(s), **_scope_base(s)}]
    if has(r"\b(acelera\w*|aperta\w*|enxug\w*|da (?:um )?ritmo|mais ritmo|ritmo melhor|melhora o ritmo|"
           r"mais enxut[oa])\b", s) and has(r"\b(ritmo|meio|comeco|final|inicio|video|edicao|partes?|isso)\b", s) and \
            not c.times and not has(r"\b\d+(?:\.\d+)?\s*x\b", s):
        return [{"op": "tighten", "param": _region_of(s), "action": "inc", "value": _v(s), **_scope_base(s)}]
    if not _complaint(s) and not has(r"\b(muito|demais|meio|ficou|ta|esta)\b", s):
        return None
    if has(FAST_W, s):
        return [{"op": "tighten", "param": _region_of(s), "action": "dec", "value": _v(s), **_scope_base(s)}]
    if has(SLOW_W, s) and not has(REQUEST, s):
        return [{"op": "tighten", "param": _region_of(s), "action": "inc", "value": _v(s), **_scope_base(s)}]
    return None


STYLE_WORDS = [
    ("trailer", r"\b(trailer|epic[oa]s?|cinematografic[oa]|de filme|filme de acao|hollywood)\b"),
    ("viral", r"\b(viraliz\w*|viral|pro algoritmo|para o algoritmo|algoritmo|bombar|estourar|engajamento|engajar)\b"),
    ("dynamic", r"\b(dinamic[oa]|frenetic[oa]|hype|agitad[oa]|eletric[oa]|energia|energetic[oa]|emocionante|"
                r"intens[oa]|ritmo (?:mais )?rapido|mais agil|mais ritmo|empolgante|animad[oa])\b"),
    ("calm", r"\b(calm[oa]|minimalista|simples|clean|sem firula|sem frescura|sem efeitos?|sem enfeites?|"
             r"sobri[oa]|discret[oa]|limp[oa]|tranquil[oa]|sem exagero|cru|crua)\b"),
    ("pro", r"\b(profissional|caprichad[oa]|bem feito|pronto (?:pra|para) postar|nivel youtuber|de youtuber|"
            r"polid[oa]|redondo|bem acabado|qualidade de canal grande|bonit\w*|lind[oa]|top|daora|massa|"
            r"melhora\w* o video|deixa o video melhor|caprich\w*)\b"),
    ("retro", r"\b(retro|vintage|antig[oa]|nostalgic[oa]|anos (?:80|90)|vhs)\b"),
    ("dark", r"\b(dark|sombri[oa]|sinistr[oa]|tens[oa]|noir|terror|macabr[oa])\b"),
    ("funny", r"\b(engracad[oa]|meme|zoeira|zueira|comedia|comic[oa]|zuera|zoado|divertid[oa])\b"),
]


def r_style(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    if has(r"\b(cor|cores|imagem|som|audio|musica|voz|legenda|texto|titulo|fonte|logo|gancho|transic\w*)\b", s):
        return None
    if has(r"\bsem efeitos? sonoros?\b", s):
        return None
    for key, pat in STYLE_WORDS:
        if has(pat, s):
            if key == "calm" and has(r"\b(som|audio|voz)\b", s):
                return None
            if action_of(s) == "off" and key not in ("calm",) and not has(r"\bsem (firula|frescura|efeit|enfeit|exagero)", s):
                return None
            return [{"op": "style", "param": key, **_scope_base(s)}]
    return None


def r_undo(c: Clause, ctx: dict) -> list[dict] | None:
    if has(r"\b(refaz|refazer|refaca)\b.*\b(desfiz|desfeito)\b|\bctrl ?y\b", c.n):
        return [{"op": "redo"}]
    if has(r"\b(desfaz|desfazer|desfaca|desfeito|ctrl ?z|volta (?:como|o que) (?:estava|era)|volta atras|"
           r"cancela o (?:ultimo|que fez))\b", c.n):
        return [{"op": "undo"}]
    return None


def r_captions(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    if not has(r"\b(legend\w*|subtitle\w*|captions?|closed caption)\b", s):
        return None
    scope, plat = scope_of(s)
    act = action_of(s)
    if has(r"\b(queim\w*|grav\w*|embut\w*|fix[ao] na imagem|na imagem|dentro do video|no video principal)\b", s) \
            and not has(r"\b(srt|arquivo)\b", s):
        return [{"op": "burn_captions", "action": "off" if act == "off" else "on"}]
    if has(r"\bso (?:no|o) (?:arquivo|srt)\b", s):
        return [{"op": "burn_captions", "action": "off"}]
    lang = "pt"
    if has(r"\b(ingles|english|en)\b", s):
        lang = "en"
    elif has(r"\b(espanhol|spanish|es)\b", s):
        lang = "es"
    op = {"op": "captions", "text": lang, "action": "off" if act == "off" else "on"}
    if scope:
        op["scope"] = scope
    if plat:
        op["platform"] = plat
    return [op]


SFX_RE = {
    "whoosh": r"\b(whoosh|swoosh|woosh|wush|vush|zum|zuum|sopro|passagem)\b",
    "impact": r"\b(impacto|boom|bum|pancada|hit|soco|batida forte|explosao)\b",
    "riser": r"\b(subida|riser|crescendo|tensao)\b",
    "pop": r"\b(pop|plop|estalo)\b",
    "ding": r"\b(ding|plim|sino|sininho|dim)\b",
}


def r_sfx(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    name = next((k for k, pat in SFX_RE.items() if has(pat, s)), None)
    generic = has(r"\b(efeitos? sonoros?|efeitos? de (?:som|audio)|sfx|sons? de efeito|efeito de impacto)\b", s)
    if name is None and not generic:
        return None
    if name == "impact" and has(r"\bzoom\b", s):
        return None            # "zoom de impacto" é câmera lenta/zoom
    act = action_of(s)
    scope, plat = scope_of(s)
    where, idx = where_of(s)
    if has(r"\b(nas transic\w*|nos cortes|em cada corte|entre os clipes|nas trocas|em cada troca)\b", s):
        where = "all"
        if scope == "shorts" and not plat and not has(r"\b(verticais|vertical|curtos)\b", s):
            scope = None       # "whoosh nos cortes": nos pontos de corte, não nos verticais
    base: dict = {}
    if scope:
        base["scope"] = scope
    if plat:
        base["platform"] = plat
    if act == "off":
        if name is None:
            return [{"op": "audio", "param": "sfx", "action": "off", **base}]
        return [{"op": "sfx_remove", "param": name, **base}]
    if name is None:
        if act in ("inc", "dec"):
            return [{"op": "audio", "param": "sfx", "action": act, "value": intensity(s), **base}]
        if where in ("cursor", "time", "all", "kills", "best", "start", "end") and where != "kills":
            name = "whoosh" if where == "all" else "impact"
        else:
            return [{"op": "audio", "param": "sfx", "action": "on", **base}]
    op = {"op": "sfx_add", "param": name, "where": where or "cursor", **base}
    if idx:
        op["index"] = idx
    if where is None and c.times:
        op["where"], op["value2"] = "time", c.secs
    return [op]


def _base(s: str) -> dict:
    scope, plat = scope_of(s)
    return {**({"scope": scope} if scope else {}), **({"platform": plat} if plat else {})}


def r_joins(c: Clause, ctx: dict) -> list[dict] | None:
    """Emendas do vídeo todo: "cortes mais suaves", "os cortes estão bruscos", "emendas dinâmicas"."""
    s = c.n
    cuts = has(r"\b(emendas?|cortes?|passagens?|passagem|trocas? de cena|juncoes|juncao|transic\w*)\b", s)
    if not cuts or where_of(s)[0] in ("cursor", "index") or has(r"\b(verticais curtos)\b", s):
        return None
    base = _base(s)
    if base.get("scope") == "shorts" and not base.get("platform") and not has(r"\b(verticais|vertical|curtos)\b", s):
        base = {}           # "suaviza os cortes": os pontos de corte, não os vídeos verticais
    if has(r"\bemendas?\b", s) and (has(r"\bsec[ao]s?\b", s) or action_of(s) == "off"):
        return [{"op": "joins", "param": "seco", **base}]
    if has(r"\b(emendas?|passagens?|transic\w*|cortes?)\b", s) and has(r"\b(de cinema|cinematografic\w*|cinema)\b", s):
        return [{"op": "joins", "param": "cinema", **base}]
    if has(r"\b(emendas?|passagens?|transic\w*)\b", s) and has(r"\b(dinamic\w*|variad\w*|agitad\w*|de montagem|animad\w*)\b", s):
        return [{"op": "joins", "param": "dinamico", **base}]
    if has(r"\b(suav\w*|macia?s?|sutil|sutis|natura(?:l|is)|flui\w*|brusc[oa]s?|abrupt[oa]s?|dur[oa]s?|sec[oa]s demais|"
           r"muito sec[oa]s?|sec[oa]s? demais|repentin[oa]s?|estranh[oa]s?|feios?)\b", s) or (_complaint(s) and has(r"\bsem (?:transic|suavi)\w*", s)):
        return [{"op": "joins", "param": "suave", **base}]
    if has(r"\bemendas?\b", s) and has(rf"{ON}|{VERB}", s):
        return [{"op": "joins", "param": "suave", **base}]
    return None


TRANS_NAMES = [   # nomes que só podem ser transição; os outros precisam de "transição" ou "entre os clipes"
    ("whip", r"\b(chicote|chicotada|whip\w*|virada (?:rapida )?de camera)\b", False),
    ("glitch", r"\b(glitch\w*|interferencia|falha digital)\b", False),
    ("wipe_right", r"\bcortina\b.*\bdireita\b", False),
    ("wipe_left", r"\b(cortina\w*|wipe\w*|varredura)\b", False),
    ("slices", r"\b(persianas?|fatias?|listras)\b", False),
    ("push_right", r"\b(empurr\w*|desliz\w*|push|slide)\b.*\bdireita\b", True),
    ("push_up", r"\b(empurr\w*|desliz\w*|push|slide)\b.*\bcima\b", True),
    ("push_down", r"\b(empurr\w*|desliz\w*|push|slide)\b.*\bbaixo\b", True),
    ("push_left", r"\b(empurr\w*|desliz\w*|push|slide)\b", True),
    ("clock", r"\b(relogio|ponteiro)\b", True),
    ("circle", r"\b(circulo|circular|iris|redonda)\b", True),
    ("diagonal", r"\bdiagonal\b", True),
    ("pixel", r"\b(pixel\w*|blocos)\b", True),
    ("blur", r"\b(desfoc\w*|desfoque|blur|borrad[oa]|borrao)\b", True),
    ("zoom", r"\bzoom\b", True),
]
BETWEEN = r"\b(transic\w*|entre (?:os |cada )?(?:cortes?|clipes?|cenas?|lances?|trechos?|partes)|nas trocas|nas emendas|em cada corte)\b"


def r_transition(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    named = next((k for k, pat, need in TRANS_NAMES if has(pat, s) and (not need or has(BETWEEN, s))), None)
    if named in ("wipe_left", "slices") and has(r"\b(som|audio|musica)\b", s):
        named = None
    opening = has(r"\b(comeca\w*|comecar|abre|abrir|inicia\w*)\b.*\b(escur\w*|do preto|no preto|com fade|preto)\b", s)
    if not opening and not named and not has(
            r"\b(transic\w*|flash|flashes|escurec\w*|fade|fades|dissolv\w*|crossfade|corte seco|"
            r"cortes secos|fundid\w*|fusao|mistura entre|tela preta|fundo preto|branco rapido)\b", s):
        return None
    act = action_of(s)
    scope, plat = scope_of(s)
    where, idx = where_of(s)
    base: dict = {}
    if scope == "shorts" and not plat and not has(r"\b(verticais|vertical|curtos)\b", s):
        scope = None           # "flash nos cortes": nos pontos de corte
    if scope:
        base["scope"] = scope
    if plat:
        base["platform"] = plat
    if named is None and has(r"\btransic\w*\b", s) and has(r"\b(mais|menos|muito)\s+(lent|long|demorad|rapid|curt)\w*", s):
        longer = has(r"\b(mais (?:lent|long|demorad)|muito (?:rapid|curt)|menos rapid)\w*", s)
        return [{"op": "transition", "action": "inc" if longer else "dec", **base}]
    end_words = has(r"\b(n?o final|n?o fim|termina\w*|acabar|encerr\w*|saida)\b", s)
    if has(r"\b(fade|escurec\w*|tela preta)\b", s) and end_words and not has(r"\btransic\w*\b", s):
        return [{"op": "end_fade", "action": "off" if act == "off" else "on", "value": c.secs}]
    if opening or (has(r"\b(no comeco|no inicio|na abertura)\b", s) and has(r"\b(fade|escur|preto)\w*", s)):
        return [{"op": "transition", "param": "black", "where": "start", "value": c.secs, **base}]
    if named:
        kind = named
    elif has(r"\bflash\w*\b|\bbranco rapido\b", s):
        kind = "flash"
    elif has(r"\b(dissolv\w*|crossfade|fundid\w*|fusao|mistura)\b", s):
        kind = "dissolve"
    elif has(r"\b(escurec\w*|fade|fades|tela preta|fundo preto)\b", s):
        kind = "black"
    elif has(r"\b(corte seco|cortes secos)\b", s):
        kind = "cut"
    else:
        kind = None
    if act == "off" and not (kind == "cut" or has(r"\bcorte seco\b", s)):
        kind = "cut"
    op = {"op": "transition", "param": kind, "value": c.secs if c.secs and c.secs <= 2 else None, **base}
    if where in ("cursor", "index", "start", "end", "kills", "best"):
        op["where"] = where
        if idx:
            op["index"] = idx
    return [op]


def r_replay(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    if not has(r"\b(replays?|repriza?|repet[ei]\w* (?:o |a |esse |esta |essa )?(?:lance|jogada|abate|kill|ace|clutch))\b", s):
        return None
    where, idx = where_of(s)
    if where is None and has(r"\blance|jogada\b", s) and has(r"\bmelhor\w*\b", s):
        where = "best"
    op: dict = {"op": "replay", **_base(s)}
    sp = _speed_val(s)
    if sp and sp < 1:
        op["value"] = sp
    if where in ("cursor", "index", "best", "kills"):
        op["where"] = where
        if idx:
            op["index"] = idx
    return [op]


HIDE_V = r"\b(escond\w*|tamp\w*|borr\w*|desfoc\w*|censur\w*|cobr\w*|pixeli[zs]\w*|ocult\w*|blur|tarj\w*)\b"
HIDE_W = [("minimap", r"\b(mini ?mapa|minimap|mapa|radar)\b"), ("killfeed", r"\b(kill ?feed|feed de abates|placar de abates)\b"),
          ("chat", r"\b(chat|bate papo|conversa|mensagens?)\b"),
          ("area", r"\b(nicks?|nickname|meu nome|nomes?|area|parte da tela|notificac\w*|canto da tela|pedaco da tela|discord)\b")]


def r_hide(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    area = next((k for k, pat in HIDE_W if has(pat, s)), None)
    if area is None or has(r"\b(logo|texto|titulo|legenda)\b", s):
        return None
    show = has(r"\b(mostra\w*|volta\w* (?:a mostrar|com)|desescond\w*|aparec\w*)\b", s) or \
        (has(r"\b(tira|tire|remov\w*)\b", s) and has(r"\b(desfoque|blur|tarja|borrao|mascara)\b", s))
    if show:
        return [{"op": "hide", "param": area, "action": "off"}]
    if not has(HIDE_V, s) and not (area != "area" and has(r"\b(tira|tire|tirar|remov\w*|some com|sem)\b", s)):
        return None
    kind = "pixel" if has(r"\bpixeli[zs]\w*\b", s) else "black" if has(r"\b(tamp\w*|tarj\w*|pret[oa]|cobr\w*)\b", s) else "blur"
    return [{"op": "hide", "param": area, "text": kind}]


def r_clip_look(c: Clause, ctx: dict) -> list[dict] | None:
    """Cor só de um clipe ("esse clipe preto e branco", "clareia o segundo clipe") e espelhar."""
    s = c.n
    where, idx = where_of(s)
    one = where in ("cursor", "index") and has(rf"\b{CLIP_W}\b", s) or has(r"\b(so|somente|apenas) (?:n?ess[ea]|n?est[ea])\b", s)
    mirror = has(r"\b(espelh\w*|invert\w* (?:a imagem|na horizontal|horizontal\w*))\b", s)
    if not one and not mirror:
        return None
    base = _base(s)
    if one:
        base["where"] = where or "cursor"
        if idx:
            base["index"] = idx
    act = action_of(s)
    if mirror:
        return [{"op": "clip_look", "param": "flip", **({"action": "off"} if act == "off" else {}),
                 **({"where": "all"} if not one else {}), **base}]
    if has(r"\bpreto e branco\b", s):
        return [{"op": "clip_look", "param": "bw", **({"action": "off"} if act == "off" else {}), **base}]
    if has(r"\b(cor|cores|imagem) (?:original|normal)\b|\bvolta\w* a cor\b", s):
        return [{"op": "clip_look", "param": "reset", **base}]
    v = intensity(s)
    if has(r"\b(clar\w*|ilumin\w*|brilho|escur\w*|luz)\b", s):
        dark = has(r"\bescur\w*\b", s)
        up = not dark if not (_complaint(s) or act == "dec") else dark
        return [{"op": "clip_look", "param": "bright", "action": "inc" if up else "dec", "value": v, **base}]
    if has(r"\bcontraste\b", s):
        return [{"op": "clip_look", "param": "contrast", "action": "dec" if act in ("dec", "off") else "inc", "value": v, **base}]
    if has(r"\b(saturac\w*|cor|cores|colorid[oa]|viv[oa]s?)\b", s):
        return [{"op": "clip_look", "param": "sat", "action": "dec" if act in ("dec", "off") else "inc", "value": v, **base}]
    return None


def r_clip_fade(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    if not has(r"\b(som|audio|volume)\b", s) or not has(r"\b(aos poucos|gradual\w*|suavemente|fade|devagarinho)\b", s):
        return None
    where, idx = where_of(s)
    if where not in ("cursor", "index") and not has(rf"\b{CLIP_W}\b", s):
        return None
    ins = has(r"\b(entr\w*|comec\w*|inicio|sobe|subir)\b", s)
    outs = has(r"\b(sai\w*|termin\w*|final|fim|some|sumir|abaix\w*|acab\w*)\b", s)
    op: dict = {"op": "clip_fade", "param": "in" if ins and not outs else "out" if outs and not ins else "both", **_base(s)}
    if c.secs and c.secs <= 10:
        op["value"] = c.secs
    if action_of(s) == "off":
        op["action"] = "off"
    if where in ("cursor", "index"):
        op["where"] = where
        if idx:
            op["index"] = idx
    return [op]


def r_trim(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    if c.times:
        return None
    if has(r"\b(apar\w*|corta\w*|tira\w*)\b.*\b(comeco|inicio|antes)\b.*\b(clipe|trecho|cursor|aqui|daqui)\b|"
           r"\b(clipe|trecho) (?:comeca|deve comecar) (?:aqui|no cursor)\b|\bcomeca (?:o clipe )?(?:aqui|daqui)\b", s):
        return [{"op": "trim", "param": "start"}]
    if has(r"\b(apar\w*|corta\w*|tira\w*)\b.*\b(final|fim|resto|depois)\b.*\b(clipe|trecho|cursor|aqui|daqui)\b|"
           r"\b(clipe|trecho) (?:termina|acaba|deve terminar) (?:aqui|no cursor)\b|\btermina (?:o clipe )?aqui\b", s):
        return [{"op": "trim", "param": "end"}]
    return None


def r_version(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    if not has(r"\b(salv\w*|guard\w*|cri\w*|faz|faca)\b", s) or not has(r"\b(versao|backup|copia de seguranca|ponto de restauracao)\b", s):
        return None
    return [{"op": "save_version", "text": c.quotes[0] if c.quotes else None}]


def r_slowmo(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    if not has(r"\b(camera lenta|camara lenta|slow ?mo\w*|slow motion|slow|lentidao|devagar|zoom de impacto|impacto)\b", s):
        return None
    if has(r"\b(impacto)\b", s) and not has(r"\b(zoom|camera|camara|slow|lenta)\b", s):
        return None
    act = action_of(s)
    scope, plat = scope_of(s)
    where, idx = where_of(s)
    base: dict = {}
    if scope:
        base["scope"] = scope
    if plat:
        base["platform"] = plat
    if where:
        base["where"] = where
    if idx:
        base["index"] = idx
    if act == "off":
        return [{"op": "slowmo_off", **base}]
    sp = _speed_val(s)
    if has(r"\b(mais lent[ao]|bem lent[ao]|super lent[ao])\b", s) and sp is None:
        sp = 0.35
    return [{"op": "slowmo", "value": sp if sp and sp < 1 else None, **base}]


def r_freeze(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    if not has(r"\b(congel\w*|freeze|frame parado|imagem parada|para a imagem|pausa a imagem|pause na imagem)\b", s):
        return None
    act = action_of(s)
    scope, plat = scope_of(s)
    where, idx = where_of(s)
    base: dict = {}
    if scope:
        base["scope"] = scope
    if plat:
        base["platform"] = plat
    if act == "off":
        return [{"op": "freeze_off", **base}]
    op = {"op": "freeze", "value": c.secs if c.secs and c.secs <= 10 else None, **base}
    if where:
        op["where"] = where
    if idx:
        op["index"] = idx
    return [op]


def r_zoom(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    if not has(r"\b(zoom|aproxim\w*|afasta\w*|mais perto)\b", s):
        return None
    act = action_of(s)
    if has(r"\bafasta\w*\b", s):
        act = "dec"
    scope, plat = scope_of(s)
    where, idx = where_of(s)
    v = _speed_val(s)
    pct = _pct(s)
    op: dict = {"op": "zoom", "action": act if act in ("off", "inc", "dec") else ("set" if (v or pct) else "inc")}
    if pct:
        op["value"] = 1 + pct / 100
    elif v:
        op["value"] = v
    elif act in ("inc", "dec") and intensity(s):
        op["value"] = intensity(s)
    if scope:
        op["scope"] = scope
    if plat:
        op["platform"] = plat
    if where:
        op["where"] = where
    if idx:
        op["index"] = idx
    return [op]


def r_speed(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    sp = _speed_val(s)
    if not (has(r"\b(aceler\w*|velocidade|mais rapid[oa]|mais devagar|desacelera\w*|rapidinho)\b", s)
            or (sp and has(r"\b\d+(?:\.\d+)?\s*x\b", s))):
        return None
    if has(r"\b(ritmo|dinamic\w*)\b", s) and not has(r"\b(clipe|trecho|parte|aqui|esse|este)\b", s):
        return None
    act = action_of(s)
    if has(r"\b(mais devagar|desacelera\w*)\b", s):
        act = "dec"
    elif has(r"\b(aceler\w*|mais rapid[oa])\b", s):
        act = "inc"
    if has(r"\b(velocidade normal|normaliza|velocidade original)\b", s):
        act = "off"
    scope, plat = scope_of(s)
    where, idx = where_of(s)
    if sp is not None and act not in ("off",):
        act = "set"
    op: dict = {"op": "speed", "action": act or "inc"}
    if sp is not None:
        op["value"] = sp
    if scope:
        op["scope"] = scope
    if plat:
        op["platform"] = plat
    if where:
        op["where"] = where
    if idx:
        op["index"] = idx
    return [op]


def r_cut(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    cutv = has(r"\b(corta\w*|corte|tira\w*|tire|remov\w*|apag\w*|exclu\w*|delet\w*|elimin\w*|pula\w*)\b", s)
    if not cutv:
        return None
    scope, plat = scope_of(s)
    base: dict = {}
    if scope:
        base["scope"] = scope
    if plat:
        base["platform"] = plat
    rng = find_range(s)
    if rng:
        return [{"op": "cut_range", "value": rng[0], "value2": rng[1], **base}]
    if c.times and has(r"\b(primeir\w*|comeco|inicio)\b", s):
        return [{"op": "cut_range", "where": "start", "value": c.secs, **base}]
    if c.times and has(r"\b(ultim\w*|final|fim)\b", s):
        return [{"op": "cut_range", "where": "end", "value": c.secs, **base}]
    if c.times and has(r"\b(a partir d[eo]|depois d[eo]|apos)\b", s):
        return [{"op": "cut_range", "value": c.secs, "value2": 1e6, **base}]
    if c.times and has(r"\b(antes d[eo]|ate)\b", s):
        return [{"op": "cut_range", "value": 0.0, "value2": c.secs, **base}]
    if has(r"\b(corta|corte|divid\w*)\s+(aqui|agora|nesse ponto|neste ponto|no cursor)\b|\bfaz (um )?corte aqui\b", s):
        return [{"op": "split", **base}]
    if has(r"\b(o|do)\s+(comeco|inicio|final|fim)\b", s) and not has(rf"\b{CLIP_W}\b", s):
        return [{"op": "_hint", "text": "Diga quanto tirar, por exemplo: “tira os primeiros 5 segundos” ou "
                                        "“corta os últimos 10 segundos”."}]
    where, idx = where_of(s)
    if has(rf"\b{CLIP_W}\b", s) and where in ("cursor", "index", "start", "end"):
        op = {"op": "delete_clip", "where": where, **base}
        if idx:
            op["index"] = idx
        return [op]
    return None


def r_split(c: Clause, ctx: dict) -> list[dict] | None:
    if has(r"\b(divid\w*|separ\w*|quebra)\b", c.n) and has(rf"\b(aqui|clipe|trecho|cursor|agora|{CLIP_W})\b", c.n):
        op: dict = {"op": "split"}
        if c.times:
            op["value"] = c.secs
        return [op]
    return None


def r_clip_audio(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    where, idx = where_of(s)
    if where is None and has(r"\b(d?o|no) (clipe|trecho)\b", s):
        where = "cursor"           # "tira o som do clipe": o clipe do cursor (ou o selecionado)
    if where not in ("cursor", "index", "start", "end", "kills", "best"):
        return None
    if not has(r"\b(som|audio|volume|mudo|mut\w*|silenci\w*)\b", s):
        return None
    if has(r"\b(musica|trilha|voz|microfone)\b", s):
        return None
    act = action_of(s)
    op: dict
    if has(r"\b(mudo|mut\w*|silenci\w*)\b", s) or (act == "off" and has(r"\b(som|audio)\b", s)):
        op = {"op": "mute_clip"}
        if has(r"\b(volta|devolve|desmut\w*|com som)\b", s):
            op["action"] = "off"
    else:
        v = _pct(s)
        op = {"op": "clip_volume", "action": act if act in ("inc", "dec") else ("set" if v else "inc")}
        if v:
            op["value"] = v / 100
    op["where"] = where
    if idx:
        op["index"] = idx
    return [op]


AUDIO_WORDS = [
    ("music_volume", r"\b(musica|trilha|som de fundo|fundo musical|beat|batida da musica)\b"),
    ("voice_volume", r"\b(voz|microfone|\bmic\b|narrac\w*|minha fala|eu falando|comentario\w*)\b"),
    ("game_volume", r"\b(som do jogo|audio do jogo|volume do jogo|jogo|tiros?|game|gameplay)\b"),
]


def r_audio(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    if has(r"\b(sincroniz\w*|no ritmo d[ao]|na batida|no tempo da musica|encaixa\w* na (?:musica|batida))\b", s):
        return [{"op": "beatsync"}]
    if has(r"\b(ducking|abaix\w* (?:a )?musica quando (?:eu )?falo|musica abaix\w* (?:na|quando|com) (?:a )?voz)\b", s):
        return [{"op": "audio", "param": "ducking", "action": "inc", "value": intensity(s)}]
    if has(r"\b(som|audio) mais limpo\b|\b(limpa\w*|melhora\w*) o (som|audio)\b", s) and action_of(s) != "off":
        return [{"op": "audio", "param": "voice_enhance", "action": "inc", "value": intensity(s)},
                {"op": "audio", "param": "compressor", "action": "inc", "value": intensity(s)}]
    if has(r"\b(ruido|chiado|limpa\w* a voz|melhora\w* a voz|voz mais limpa|tratamento da voz)\b", s):
        act = action_of(s)
        return [{"op": "audio", "param": "voice_enhance", "action": "off" if act == "off" else
                 "dec" if act == "dec" else "inc", "value": intensity(s)}]
    for param, pat in AUDIO_WORDS:
        if has(pat, s):
            if param == "game_volume" and not has(r"\b(som|audio|volume|alto|baixo|tiros?|mudo)\b", s):
                return None
            act = action_of(s)
            if has(r"\b(mais alt[oa]|alt[oa])\b", s):
                act = "inc"
            elif has(r"\b(mais baix[oa]|baix[oa])\b", s):
                act = "dec"
            v = _pct(s)
            if act is None and v is None:
                return None
            op = {"op": "audio", "param": param, "action": "set" if v is not None and act in ("on", None) else act}
            if v is not None:
                op["value"] = v / 100 if op["action"] == "set" else None
            elif act in ("inc", "dec"):
                op["value"] = intensity(s)
            if param == "music_volume" and act == "on":
                op["action"] = "on"
            return [op]
    if has(r"\b(volume|som)\b", s) and has(r"\b(geral|final|do video|tudo|todo)\b|\bmais alt[oa]\b|\bmais baix[oa]\b", s):
        act = "inc" if has(r"\b(aumenta\w*|mais alt[oa]|sobe|suba)\b", s) else "dec" if has(DEC, s) else None
        if act:
            return [{"op": "audio", "param": "loudness", "action": act}]
    return None


COLOR_WORDS = [
    ("contrast", r"\b(contraste)\b"),
    ("saturation", r"\b(saturac\w*|saturad[oa]|cores|colorid[oa]|cor viva|cores vivas|cor forte|cores fortes|vivas?|vivos?)\b"),
    ("vibrance", r"\b(vibranc\w*)\b"),
    ("sharpen", r"\b(nitidez|nitid[oa]|definic\w*|definid[oa]|sharpen|afiad[oa])\b"),
    ("temperature", r"\b(temperatura|quente|frio|fria|azulad[oa]|amarelad[oa]|alaranjad[oa])\b"),
    ("tint", r"\b(tinta|magenta|esverdead[oa]|rosad[oa])\b"),
    ("gamma", r"\b(gama|gamma|meios? ?tons|sombras)\b"),
    ("black", r"\b(pretos?)\b"),
    ("brightness", r"\b(brilho|claro|clara|escuro|escura|exposic\w*|luz|iluminac\w*|ilumin\w*)\b"),
]


def r_color(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    if has(r"\bpreto e branco\b", s):
        if action_of(s) == "off":
            return [{"op": "color_preset", "param": "auto"}]
        return [{"op": "color_preset", "param": "bw"}]
    if has(r"\b(corrig\w*|ajust\w*|arrum\w*|melhora\w*|consert\w*)\s+(a\s+)?(cor|cores|imagem|iluminacao)\b|"
           r"\bcor automatica\b|\bcorrecao automatica\b", s):
        return [{"op": "color_preset", "param": "auto"}]
    if has(r"\b(cor original|sem correcao|tira\w* a correcao|sem filtro|tira\w* o filtro|imagem original|"
           r"desfaz\w* a cor|cores originais)\b", s):
        return [{"op": "color_preset", "param": "original"}]
    if has(r"\b(cinematic\w*|cinema|impactante|punchy|mais dramatic\w*)\b", s) and \
            has(r"\b(cor|imagem|look|visual|deixa|filtro|cara|estilo|jeito|tipo)\b", s):
        return [{"op": "color_preset", "param": "punchy"}]
    if has(r"\b(cor|cores|imagem|look|visual)\b.*\b(vibrante|vivid\w*)\b|\b(vibrante|vivid)\b", s):
        return [{"op": "color_preset", "param": "vivid"}]
    if has(r"\b(cor|imagem|look|visual)\b.*\b(neutr\w*|natural)\b", s):
        return [{"op": "color_preset", "param": "neutral"}]
    if has(r"\b(cor|imagem|look|visual)\b.*\b(suave|lavad[oa]|soft)\b", s):
        return [{"op": "color_preset", "param": "soft"}]
    ops = []
    for param, pat in COLOR_WORDS:
        if not has(pat, s):
            continue
        act = action_of(s)
        if param == "brightness":
            if has(r"\b(clar[oa]|ilumin\w*)\b", s) and act not in ("dec",):
                act = "inc" if act != "off" else "off"
            if has(r"\b(escur[oa])\b", s):
                act = "inc" if act == "off" or has(r"\bmenos escur", s) else "dec"
            elif has(r"\bmenos clar[oa]\b", s):
                act = "dec"
        if param == "temperature":
            if has(r"\b(quente|amarelad[oa]|alaranjad[oa])\b", s):
                act = "dec" if has(r"\b(menos)\b", s) else "inc"
            elif has(r"\b(frio|fria|azulad[oa])\b", s):
                act = "inc" if has(r"\b(menos)\b", s) else "dec"
        if param == "saturation" and has(r"\b(lavad[oa]|apagad[oa]|desbotad[oa])\b", s):
            act = "dec"
        if param == "black" and not has(r"\b(pretos|o preto|nivel de preto)\b", s):
            continue
        if act is None:
            continue
        v = _pct(s)
        op = {"op": "color", "param": param, "action": act}
        if v is not None and act in ("inc", "dec"):
            op["value"] = max(0.25, min(5.0, v / (COLOR_STEP_PCT.get(param, 10))))
        elif act in ("inc", "dec") and intensity(s):
            op["value"] = intensity(s)
        if act == "on":
            op["action"] = "inc"
        ops.append(op)
        break
    return ops or None


COLOR_STEP_PCT = {"contrast": 8, "saturation": 12, "brightness": 5, "sharpen": 20, "vibrance": 20, "temperature": 15,
                  "tint": 10, "gamma": 8}


def r_text(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    cta = has(r"\b(inscreva\w*|se inscreve|inscrever|segue|siga|seguir|deixa o like|curt[ae]|chamada|cta|"
              r"ativa o sininho)\b", s)
    if not (has(r"\b(texto|textos|titulo|escrev\w*|escrit[oa]|letreiro|frase|lettering|legenda de texto|rodape|"
                r"nome do jogador)\b", s) or cta or (c.quotes and has(ON, s))):
        return None
    if has(r"\bgancho\b", s):
        return None
    act = action_of(s)
    scope, plat = scope_of(s)
    where, idx = where_of(s)
    base: dict = {}
    if scope:
        base["scope"] = scope
    if plat:
        base["platform"] = plat
    if act == "off" and not c.quotes:
        return [{"op": "text_remove", **base}]
    text = _free_text(c)
    preset = None
    if cta:
        preset = "cta"
        if not text:
            text = "SEGUE PRA MAIS" if has(r"\b(segue|siga|seguir)\b", s) else "INSCREVA-SE"
    elif has(r"\b(rodape|nome do jogador|lower third)\b", s):
        preset = "lower"
    elif has(r"\btitulo\b", s):
        preset = "title"
    elif has(r"\b(destaque|hype)\b", s):
        preset = "hype"
    if act == "off" and c.quotes:
        return [{"op": "text_remove", "text": c.quotes[0], **base}]
    op: dict = {"op": "text_add", "text": text, "param": preset, **base}
    dur = re.search(rf"\b(?:por|durante)\s+({NUM})\s*({U_S})\b", s)
    if dur:
        op["value"] = (num_value(dur.group(1)) or 2.5)
    if where in ("start", "end", "cursor", "kills", "best"):
        op["where"] = where
        if idx:
            op["index"] = idx
    elif c.times:
        t = [x for x in c.times if not dur or x.start != dur.start(1)]
        if t:
            op["where"], op["value2"] = "time", t[0].secs
    if cta and "where" not in op:
        op["where"] = "end"
    return [op]


def r_hook(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    if not has(r"\bgancho\b", s):
        return None
    act = action_of(s)
    scope, plat = scope_of(s)
    op: dict = {"op": "hook"}
    if scope:
        op["scope"] = scope
    if plat:
        op["platform"] = plat
    if act == "off" and not c.quotes:
        op["action"] = "off"
        return [op]
    op["text"] = _free_text(c)
    if c.times:
        op["value"] = c.secs
    return [op]


def r_layout(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    if has(r"\b(transic\w*|entre os (?:clipes|cortes|lances))\b", s):
        return None
    if has(r"\b(facecam|webcam|camera em cima|minha camera|tela dividida|dividir a tela|split)\b", s):
        lay = "split"
    elif has(r"\b(desfoc\w*|blur|borrad[oa]|fundo desfoc\w*|inteiro com fundo)\b", s):
        lay = "blur"
    elif has(r"\b(recort\w*|tela cheia|preench\w*|crop|enquadramento cheio)\b", s):
        lay = "crop"
    else:
        return None
    if has(r"\b(sem|tira\w*)\b", s) and lay == "split":
        lay = "crop"
    scope, plat = scope_of(s)
    op: dict = {"op": "layout", "param": lay}
    if scope:
        op["scope"] = scope
    if plat:
        op["platform"] = plat
    return [op]


def r_export(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    ops = []
    m = re.search(r"\b(720|1080|1440|2160)\s*p?\b|\b(4k|2k|full ?hd|hd)\b", s)
    if m and has(r"\b(export\w*|render\w*|resoluc\w*|qualidade|em|salva\w*|sai\w*|\d{3,4}p|4k|2k|full ?hd)\b", s):
        v = int(m.group(1)) if m.group(1) else {"4k": 2160, "2k": 1440, "fullhd": 1080, "full hd": 1080, "hd": 720}[m.group(2)]
        ops.append({"op": "export_settings", "param": "resolution", "value": v})
    m = re.search(r"\b(24|25|30|50|60)\s*(fps|quadros)\b", s)
    if m:
        ops.append({"op": "export_settings", "param": "fps", "value": float(m.group(1))})
    if has(r"\bqualidade\b", s):
        q = "maxima" if has(r"\b(maxima|melhor|maior|maximo)\b", s) else "rapida" if has(r"\b(rapida|baixa|menor)\b", s) else "alta"
        ops.append({"op": "export_settings", "param": "quality", "text": q})
    if has(r"\b(tela final|end ?screen|tela de encerramento|elementos finais)\b", s):
        ops.append({"op": "end_screen", "action": "off" if action_of(s) == "off" else "on",
                    "value": c.secs if c.secs and c.secs <= 20 else None})
    if has(r"\b(export\w*|renderiz\w*|gera\w* o (?:video|arquivo|mp4)|salva\w* o video|baixa\w* o video)\b", s) and \
            not has(r"\b(configur\w*|resoluc\w*|qualidade)\b", s) and not [o for o in ops if o["op"] == "export_settings"]:
        scope, plat = scope_of(s)
        if has(r"\b(tudo|todos|todas|os dois|ambos)\b", s):
            scope = "all"
        op = {"op": "export"}
        if scope:
            op["scope"] = scope
        if plat:
            op["platform"] = plat
        ops.append(op)
    return ops or None


def r_shorts(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    if not has(r"\b(cortes?|shorts|verticais|tiktoks|reels|videos curtos)\b", s):
        return None
    if not has(r"\b(ger\w*|cri\w*|faz|faca|fazer|refaz\w*|refaca|mais|novos?)\b", s):
        return None
    if has(r"\b(transic\w*|seco|aqui|trecho|flash)\b", s):
        return None
    m = re.search(rf"\b({NUM})\s+(?:novos?\s+)?(?:cortes?|shorts|videos|verticais|tiktoks|reels)\b", s) or \
        re.search(rf"\b({NUM})\s+(?:cortes?\s+)?(?:por|em cada|para cada|pra cada)\s+(?:plataforma|rede)\b", s)
    n = num_value(m.group(1)) if m else None
    if has(r"\bmais\b", s) and n:
        return [{"op": "shorts_regen", "action": "inc", "value": n}]
    return [{"op": "shorts_regen", "value": n}]


def r_mode(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    mode = None
    if has(r"\b(modo|para|pra|como)\s+(lol|league|league of legends)\b|\bmodo lol\b", s):
        mode = "lol"
    elif has(r"\b(modo|para|pra|como)\s+(cs|cs2|cs 2|counter|counter strike)\b|\bmodo cs2?\b", s):
        mode = "cs2"
    elif has(r"\bmodo livre\b", s):
        mode = "free"
    fmt = None
    if has(r"\bfrag ?movie\b", s):
        fmt = "fragmovie"
        mode = mode or "cs2"
    elif has(r"\bmontagem\b", s):
        fmt = "montage"
    elif has(r"\b(highlights|melhores momentos)\b", s) and has(r"\b(formato|modo|como|vira|virar|em)\b", s):
        fmt = "highlights"
    elif has(r"\b(resumo|partida resumida|resumida)\b", s):
        fmt = "summary"
    if mode is None and fmt is None:
        return None
    op: dict = {"op": "mode", "param": mode or ctx.get("mode") or "free"}
    if fmt:
        op["text"] = fmt
    t = [x for x in find_times(s)]
    if t:
        op["value"] = t[0].secs
    return [op]


def r_logo(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    if not has(r"\b(logo|logotipo|marca d.?agua|watermark)\b", s):
        return None
    act = action_of(s)
    pos = None
    top = has(r"\b(superior|em cima|no topo|alto)\b", s)
    bottom = has(r"\b(inferior|embaixo|em baixo|rodape|baixo)\b", s)
    left = has(r"\besquerd\w*\b", s)
    right = has(r"\bdireit\w*\b", s)
    if left or right or top or bottom:
        pos = ("b" if bottom and not top else "t") + ("l" if left else "r")
    if has(r"\b(transparen\w*|apagad[oa]|discret\w*|opac\w*|visivel)\b", s):
        a = "dec" if has(r"\b(mais transparen\w*|apagad[oa]|discret\w*|menos visivel)\b", s) else "inc"
        return [{"op": "logo", "param": "opacity", "action": a}]
    if pos:
        return [{"op": "logo", "param": "pos", "text": pos}]
    if act == "off":
        return [{"op": "logo", "action": "off"}]
    if has(r"\b(maior|aumenta\w*|grande)\b", s):
        return [{"op": "logo", "param": "size", "action": "inc", "value": intensity(s)}]
    if has(r"\b(menor|diminu\w*|pequen\w*|reduz\w*)\b", s):
        return [{"op": "logo", "param": "size", "action": "dec", "value": intensity(s)}]
    return [{"op": "logo", "action": "on"}]


def r_duration(c: Clause, ctx: dict) -> list[dict] | None:
    s = c.n
    scope, plat = scope_of(s)
    base: dict = {}
    if scope:
        base["scope"] = scope
    if plat:
        base["platform"] = plat
    if has(r"\b(mais curt[oa]|encurt\w*|menor|reduz\w* o (?:video|tempo|tamanho)|diminu\w* o (?:video|tempo|tamanho)|"
           r"mais rapid[oa] de ver|mais dinamic[oa]|ritmo mais rapido|mais agil|mais enxut[oa])\b", s) and not c.times:
        return [{"op": "duration", "action": "dec", "value": intensity(s), **base}]
    if has(r"\b(mais long[oa]|alonga\w*|estica\w*|maior|aumenta\w* o (?:video|tempo|tamanho))\b", s) and not c.times \
            and (has(r"\b(video|tempo|tamanho|duracao|ele|corte|deixa)\b", s) or len(s.split()) <= 3):
        return [{"op": "duration", "action": "inc", "value": intensity(s), **base}]
    if has(r"\bmetade\b", s) and has(r"\b(tamanho|duracao|tempo|video)\b", s):
        return [{"op": "duration", "action": "dec", "value": 3.1, **base}]     # 0,8^3,1 ≈ 0,5
    if not c.times:
        return None
    if not has(r"\b(duracao|tempo|tamanho|video|deixa\w*|quero|faz|faca|encurt\w*|reduz\w*|aumenta\w*|ajust\w*|"
               r"ter|tenha|com|de|para|pra|corte|short|minutos?|segundos?)\b", s):
        return None
    if has(r"\b(por|durante|em|no|na|aos|ao|ate|a partir|depois|antes)\s+(?:\d|um|uma|dois|tres|quatro|cinco|meio)", s) \
            and not has(r"\b(com|de|para|pra|duracao|tamanho|ter|tenha)\s+(?:\d|um|uma|dois|tres|quatro|cinco|meio)", s):
        return None
    secs = c.secs
    if has(r"\b(mais|aumenta\w*)\s+(?:\d|um|uma|dois|tres|meio)", s) and not has(r"\bcom\b", s):
        return [{"op": "duration", "action": "inc", "value": max(secs, 5.01), **base}]
    if has(r"\b(menos|tira\w* )\s*(?:\d|um|uma|dois|tres|meio)", s) and not has(r"\bcom\b", s):
        return [{"op": "duration", "action": "dec", "value": max(secs, 5.01), **base}]
    return [{"op": "duration", "action": "set", "value": secs, **base}]


RULES = [r_undo, r_version, r_hide, r_replay, r_joins, r_clip_look, r_clip_fade, r_problem, r_pace, r_style, r_captions,
         r_mode, r_logo, r_layout, r_hook, r_text, r_sfx, r_transition, r_freeze, r_slowmo, r_zoom, r_clip_audio, r_trim,
         r_cut, r_split, r_speed, r_audio, r_color, r_export, r_shorts, r_duration]


# ---------------------------------------------------------------------------
# Entrada
# ---------------------------------------------------------------------------

@dataclass
class Parsed:
    ops: list[dict]
    unknown: list[str]
    parts: int
    hints: list[str] = field(default_factory=list)
    fixes: list[tuple[str, str]] = field(default_factory=list)     # (escrito, entendido como)
    sources: list[str] = field(default_factory=list)                # trecho escrito de cada operação
    words: int = 0
    loose: list[str] = field(default_factory=list)                  # palavras que nenhuma regra conhece, nos trechos entendidos
    nuance: list[str] = field(default_factory=list)                 # exceções e condições que as regras não seguem
    vague: list[str] = field(default_factory=list)                  # trechos entendidos só em parte (loose ou nuance)

    @property
    def complete(self) -> bool:
        return bool(self.ops) and not self.unknown and not self.hints


def parse(text: str, ctx: dict | None = None, extra_rules: list | None = None) -> Parsed:
    """`extra_rules` são tentadas antes das regras comuns (o pedido inicial usa isso)."""
    ctx = dict(ctx) if isinstance(ctx, dict) else {}
    if extra_rules:
        ctx["_extra_rules"] = list(extra_rules)
    raw = (text or "").strip()[:2000]
    low = "".join(ch.lower() if len(ch.lower()) == 1 else ch for ch in raw)    # mesmo tamanho do original
    quotes: list[tuple[int, int, str]] = []
    for m in QUOTE_RE.finditer(raw):
        q = (m.group(1) or m.group(2) or "").strip()
        if q:
            quotes.append((m.start(), m.end(), q))
    n = strip_accents(low)
    n = re.sub(r"(\d),(\d)", r"\1.\2", n)
    n = re.sub(r"[‘’´`]", "'", n)
    # o texto entre aspas não é lido como comando ("tira" dentro de um título)
    masked = list(n)
    for a, b, _q in quotes:
        for i in range(a + 1, b - 1):
            masked[i] = "_" if masked[i] != " " else " "
    n_m = "".join(masked)
    spans = [(a, b) for a, b, _q in quotes]
    parts = split_parts(n_m, spans)
    ops: list[dict] = []
    unknown: list[str] = []
    hints: list[str] = []
    last_verb = ""
    last_scope: dict = {}
    fixes: list[tuple[str, str]] = []
    sources: list[str] = []
    loose: list[str] = []
    nuance: list[str] = []
    vague: list[str] = []
    for a, b in parts:
        seg_n, seg_fixes = normalize(n_m[a:b].strip())
        seg_raw = raw[a:b].strip()
        if not seg_n.strip(" _"):
            continue
        qs = [q for qa, qb, q in quotes if qa >= a and qb <= b]
        res = _parse_clause(seg_n, seg_raw, qs, ctx)
        if res is not None:
            fixes += [f for f in seg_fixes if f not in fixes]
        if res is None and last_verb and not re.search(VERB, seg_n):
            res = _parse_clause(f"{last_verb} {seg_n}", seg_raw, qs, ctx)
        m = re.search(VERB, seg_n)
        if m:
            last_verb = m.group(1)
        if res is None:
            unknown.append(seg_raw)
            continue
        lw, nu = loose_words(seg_n), NUANCE_RE.findall(seg_n)
        if lw or nu:
            loose += [w for w in lw if w not in loose]
            nuance += nu
            vague.append(seg_raw)
        hints += [o["text"] for o in res if o.get("op") == "_hint"]
        res = [o for o in res if o.get("op") != "_hint"]
        # "no tiktok, fundo desfocado e legenda": as partes seguintes valem para o mesmo vídeo
        sc = scope_of(seg_n)
        if res and all(o["op"] == "_brief" for o in res):
            pass                                   # "sem cortes verticais" no pedido não vale para o resto
        elif sc[0]:
            last_scope = {"scope": sc[0], **({"platform": sc[1]} if sc[1] else {})}
        elif last_scope:
            for o in res:
                if not o.get("scope") and not o.get("platform") and o["op"] not in GLOBAL_OPS:
                    o.update(last_scope)
        ops += res
        sources += [seg_raw] * len(res)
    # dois pedidos de modo no mesmo comando: vale o último
    modes = [i for i, o in enumerate(ops) if o["op"] == "mode"]
    keep = [i for i, o in enumerate(ops) if o["op"] != "mode" or i == modes[-1]]
    return Parsed([ops[i] for i in keep], unknown, len(parts), hints, fixes, [sources[i] for i in keep], len(raw.split()), loose, nuance, vague)


GLOBAL_OPS = {"undo", "redo", "mode", "color", "color_preset", "audio", "export_settings", "end_screen", "end_fade",
              "burn_captions", "logo", "shorts_regen", "hide", "save_version"}


def _parse_clause(n: str, raw: str, quotes: list[str], ctx: dict) -> list[dict] | None:
    c = Clause(n, raw, quotes, find_times(n))
    for rule in ctx.get("_extra_rules", []) + RULES:
        res = rule(c, ctx)
        if res:
            return [o for o in res if o]
    return None


# ---------------------------------------------------------------------------
# Sugestões ("você quis dizer...") quando algo não foi entendido
# ---------------------------------------------------------------------------

EXAMPLES = [
    "mais contraste", "deixa mais claro", "tá escuro", "cor vibrante", "cara de cinema", "preto e branco",
    "menos saturação", "mais quente", "mais nitidez", "correção automática de cor",
    "música mais baixa", "a música tá abafando a voz", "aumenta a voz", "melhora a voz", "o som tá baixo",
    "tira a música", "sincroniza com a batida", "som mais limpo",
    "deixa com 8 minutos", "mais curto", "mais longo", "o meio tá arrastado", "tira as partes paradas",
    "tá muito corrido", "demora pra começar",
    "câmera lenta nos abates", "zoom nos abates", "congela o melhor lance", "acelera esse trecho 1.5x",
    "tira a câmera lenta", "flash entre os cortes", "dissolve no começo",
    "emendas mais suaves", "emendas dinâmicas", "transição de chicote entre os clipes", "glitch entre os cortes",
    "transição de zoom", "replay do melhor lance", "esconde o chat", "pixeliza o minimapa", "esse clipe preto e branco",
    "clareia esse clipe", "espelha esse clipe", "o som desse clipe entra aos poucos", "começa o clipe aqui",
    "termina o clipe aqui", "salva uma versão", "corte seco em tudo", "escurece o final",
    'coloca o texto "QUE JOGADA" no começo', "gancho: ACE NO ÚLTIMO ROUND", "inscreva-se no final", "tira os textos",
    "whoosh nos cortes", "impacto nos abates", "tira os efeitos sonoros",
    "legenda em português", "tira a legenda", "grava a legenda no vídeo",
    "fundo desfocado", "facecam em cima no TikTok", "deixa o reels com 25 segundos",
    "refaz os cortes com 4 por plataforma",
    "estilo trailer", "deixa mais dinâmico", "sem firula", "deixa profissional", "pra viralizar", "estilo retrô",
    "tira os primeiros 10 segundos", "corta de 1:20 até 1:35", "apaga esse clipe", "divide aqui",
    "logo no canto superior direito", "exporta em 1080p 60 fps", "exporta tudo", "desfaz", "modo LoL",
]
_STOP = set("""a o as os um uma uns umas de do da dos das no na nos nas em e que com sem para por pelo pela ao aos
me mim eu voce isso esse essa este esta aqui ali ai ta tao esta estao ficou muito pouco bem meio mais menos deixa
deixe faz faca quero coloca tira poe bota pode poderia queria gostaria tudo todo toda todos todas so video
videos coisa negocio legal""".split())


def _keys(text: str) -> set[str]:
    n, _ = normalize(strip_accents(text.lower()))
    return {w[:5] for w in re.findall(r"[a-z0-9]+", n) if w not in _STOP and len(w) >= 2}


_EX_KEYS: list[tuple[str, set[str]]] | None = None


def suggest(text: str, k: int = 3) -> list[str]:
    """Frases de exemplo parecidas com o que foi escrito (palavras em comum)."""
    global _EX_KEYS
    if _EX_KEYS is None:
        _EX_KEYS = [(e, _keys(e)) for e in EXAMPLES]
    mine = _keys(text)
    scored = []
    for i, (e, ks) in enumerate(_EX_KEYS):
        common = len(mine & ks)
        if common:
            scored.append((-common / (len(ks) ** 0.5), i, e))
    scored.sort()
    out = [e for _s, _i, e in scored[:k]]
    for e in ("mais contraste", "o meio tá arrastado", "câmera lenta nos abates", "legenda em português"):
        if len(out) >= k:
            break
        if e not in out:
            out.append(e)
    return out
