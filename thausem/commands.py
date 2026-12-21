"""Operações de edição pedidas por comando ("mais contraste", "câmera lenta nos abates"...).

Cada operação é um dicionário pequeno, o mesmo formato para o entendedor local
(command_parser.py) e para a IA opcional (ai.py):

    {"op": "color", "param": "contrast", "action": "inc", "value": None, ...}

Campos (todos opcionais, menos `op`):
    scope   current | main | shorts | all     em qual vídeo (padrão: o aberto no editor)
    platform tiktok | reels | shorts | tiktok60   filtra os cortes verticais
    where   cursor | selected | kills | best | all | start | end | time | index
    param   o que mexer (parâmetro de cor/áudio, efeito, predefinição, layout...)
    action  inc | dec | set | on | off
    value   número (segundos, quantidade, velocidade, zoom...)
    value2  segundo número (fim de um trecho, fps...)
    index   posição (1 = primeiro; -1 = último); com where=best, quantos melhores lances
    text    texto livre

`apply_ops` aplica tudo no projeto (dicionário do project.json) e devolve o que
fez em português, o que não conseguiu e os trabalhos a iniciar (legendas,
exportação). O servidor salva o projeto e devolve para o editor, onde Ctrl+Z
desfaz o comando inteiro.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from . import autoedit, beats
from .profiles import NEUTRAL_COLOR, PLATFORMS, PROFILES, get_profile, short_rule
from .retime import FREEZE_SPAN, clip_out_length, clip_pieces, sequence, src_to_out_in_clip, timeline_length
from .transitions import (JOIN_STYLES, TRANSITION_DEFAULT, TRANSITIONS as TRANSITION_INFO, apply_joins, contiguous,
                          is_source, joins_of, joint_keys, same_image, set_transition, smooth_new)

PACE_REGIONS = {"start": "no começo", "middle": "no meio", "end": "no final", "all": ""}
# segundos mínimos guardados antes e depois do lance ao tirar as partes paradas
PACE_KEEP = {"cs2": (1.0, 0.7), "lol": (1.8, 1.2), "free": (1.2, 0.9)}

# Estilos prontos: cada um é uma lista de operações comuns (Ctrl+Z desfaz tudo junto)
STYLES = {
    "trailer": ("trailer", [
        {"op": "color_preset", "param": "punchy"},
        {"op": "joins", "param": "cinema"},
        {"op": "slowmo", "where": "best", "index": 3},
        {"op": "sfx_add", "param": "riser", "where": "start"},
        {"op": "end_fade", "value": 2.0},
    ]),
    "dynamic": ("dinâmico", [
        {"op": "tighten", "param": "all", "action": "inc"},
        {"op": "zoom", "action": "inc", "where": "kills"},
        {"op": "joins", "param": "dinamico"},
        {"op": "sfx_add", "param": "whoosh", "where": "all"},
    ]),
    "calm": ("limpo, sem efeitos", [
        {"op": "joins", "param": "seco", "value": 0.25},
        {"op": "slowmo_off"},
        {"op": "freeze_off"},
        {"op": "audio", "param": "sfx", "action": "off"},
        {"op": "color_preset", "param": "neutral"},
    ]),
    "pro": ("profissional", [
        {"op": "color_preset", "param": "auto"},
        {"op": "audio", "param": "voice_enhance", "action": "on"},
        {"op": "audio", "param": "compressor", "action": "on"},
        {"op": "audio", "param": "loudness", "action": "set", "value": -14.0},
        {"op": "end_fade", "value": 1.5},
    ]),
    "retro": ("retrô", [
        {"op": "color_preset", "param": "soft"},
        {"op": "color", "param": "temperature", "action": "inc", "value": 2.0},
        {"op": "color", "param": "saturation", "action": "dec"},
    ]),
    "dark": ("sombrio", [
        {"op": "color", "param": "contrast", "action": "inc", "value": 2.0},
        {"op": "color", "param": "brightness", "action": "dec"},
        {"op": "color", "param": "saturation", "action": "dec", "value": 2.0},
        {"op": "color", "param": "temperature", "action": "dec"},
    ]),
    "funny": ("engraçado", [
        {"op": "freeze", "where": "best"},
        {"op": "zoom", "action": "inc", "where": "best", "value": 1.35},
        {"op": "sfx_add", "param": "pop", "where": "best"},
    ]),
    "viral": ("para viralizar", [
        {"op": "tighten", "param": "start", "action": "inc", "value": 2.0},
        {"op": "tighten", "param": "all", "action": "inc"},
        {"op": "zoom", "action": "inc", "where": "kills"},
        {"op": "captions", "action": "on", "text": "pt"},
    ]),
}

SCOPES = ("current", "main", "shorts", "all")
WHERES = ("cursor", "selected", "kills", "best", "all", "start", "end", "time", "index")
ACTIONS = ("inc", "dec", "set", "on", "off")
SHORT_PLATFORMS = ("tiktok", "reels", "shorts", "tiktok60")

COLOR_PARAMS = {
    # parâmetro: (passo, mínimo, máximo, nome)
    "brightness": (0.05, -0.5, 0.5, "brilho"),
    "contrast": (0.08, 0.3, 2.5, "contraste"),
    "saturation": (0.12, 0.0, 3.0, "saturação"),
    "vibrance": (0.2, -2.0, 2.0, "vibrância"),
    "temperature": (0.15, -1.0, 1.0, "temperatura"),
    "tint": (0.1, -1.0, 1.0, "tinta"),
    "sharpen": (0.2, 0.0, 1.5, "nitidez"),
    "gamma": (0.08, 0.3, 3.0, "meios-tons"),
    "black": (0.02, 0.0, 0.3, "pretos"),
    "white": (0.03, 0.6, 1.0, "brancos"),
}
COLOR_PRESETS = {"auto": "correção automática", "neutral": "neutra", "vivid": "vibrante", "punchy": "impactante",
                 "soft": "suave", "original": "original (sem correção)", "bw": "preto e branco"}

AUDIO_PARAMS = {
    # parâmetro: (fator/passo, mínimo, máximo, padrão ao ligar, nome)
    "game_volume": (1.25, 0.0, 4.0, 1.0, "som do jogo"),
    "voice_volume": (1.25, 0.0, 4.0, 1.0, "voz"),
    "music_volume": (1.3, 0.0, 2.0, 0.22, "música"),
    "sfx": (1.3, 0.0, 2.0, 0.5, "efeitos sonoros automáticos"),
    "ducking": (1.3, 0.0, 2.0, 1.0, "música abaixando sob a voz"),
    "voice_enhance": (1.3, 0.0, 2.0, 1.0, "tratamento da voz"),
    "compressor": (1.25, 0.0, 2.0, 1.0, "compressor"),
    "loudness": (1.5, -20.0, -9.0, -14.0, "volume final (LUFS)"),
}

TRANSITIONS = {k: t.say for k, t in TRANSITION_INFO.items()}
JOIN_NAMES = {"suave": "suaves", "dinamico": "dinâmicas", "cinema": "de cinema", "seco": "secas"}
# Áreas do HUD para esconder (fração da tela, HUD padrão 16:9): a pessoa ajusta arrastando na prévia
HIDE_AREAS = {
    "chat": ("chat", {"lol": (0.0, 0.60, 0.26, 0.21), "cs2": (0.0, 0.70, 0.28, 0.18), "free": (0.0, 0.65, 0.28, 0.2)}),
    "minimap": ("minimapa", {"lol": (0.84, 0.72, 0.16, 0.28), "cs2": (0.0, 0.0, 0.17, 0.3), "free": (0.8, 0.7, 0.2, 0.3)}),
    "killfeed": ("kill feed", {"lol": (0.80, 0.18, 0.20, 0.30), "cs2": (0.72, 0.05, 0.28, 0.22),
                               "free": (0.72, 0.05, 0.28, 0.22)}),
    "area": ("área", {"free": (0.38, 0.42, 0.24, 0.14)}),
}
HIDE_KINDS = {"blur": "desfocado", "pixel": "pixelado", "black": "tampado de preto"}
CLIP_LOOK = {   # parâmetro: (passo, mínimo, máximo, padrão, nome)
    "bright": (0.08, -0.5, 0.5, 0.0, "brilho"), "contrast": (0.12, 0.4, 2.0, 1.0, "contraste"),
    "sat": (0.25, 0.0, 3.0, 1.0, "saturação"),
}
LAYOUTS = {"crop": "recorte em tela cheia", "blur": "inteiro com fundo desfocado", "split": "facecam em cima"}
LOGO_POS = {"tl": "canto superior esquerdo", "tr": "canto superior direito", "bl": "canto inferior esquerdo",
            "br": "canto inferior direito"}
SFX_NAMES = {"whoosh": "whoosh", "impact": "impacto", "riser": "subida", "pop": "pop", "ding": "ding"}

# Mesmos modelos de texto da interface (aba Texto). y: (horizontal, vertical)
TEXT_PRESETS = {
    "title": {"label": "Título", "text": "TÍTULO", "size": 0.11, "y": (0.2, 0.4), "style": "outline", "anim": "pop",
              "color": "#FFFFFF"},
    "hype": {"label": "Destaque", "text": "QUE JOGADA!", "size": 0.095, "y": (0.5, 0.4), "style": "outline",
             "anim": "pop", "color": "#FFE500"},
    "lower": {"label": "Rodapé", "text": "Nome do jogador", "size": 0.055, "y": (0.86, 0.72), "style": "box",
              "anim": "slide", "color": "#FFFFFF"},
    "cta": {"label": "Inscreva-se", "text": "INSCREVA-SE", "size": 0.075, "y": (0.82, 0.68), "style": "box",
            "anim": "pop", "color": "#FFFFFF", "box_color": "#E5484D"},
}

OPS = {
    "undo": "desfazer o último passo",
    "redo": "refazer",
    "duration": "duração do vídeo (value = segundos; action inc/dec sem value = +25%/-20%)",
    "mode": "modo e formato da pré-edição (param = free|lol|cs2, text = formato)",
    "color": "ajuste de cor (param = brightness|contrast|saturation|vibrance|temperature|tint|sharpen|gamma|black|white)",
    "color_preset": "predefinição de cor (param = auto|neutral|vivid|punchy|soft|original|bw)",
    "audio": "volume/áudio (param = game_volume|voice_volume|music_volume|sfx|ducking|voice_enhance|compressor|loudness)",
    "beatsync": "encaixa os cortes na batida da música",
    "transition": "transição entre clipes (param = uma das transições da lista; value = duração; where = em qual corte)",
    "joins": "emendas entre os clipes do vídeo todo, imagem e som (param = suave|dinamico|cinema|seco; value = segundos "
             "de mistura do som)",
    "replay": "repete um lance em câmera lenta logo depois dele, com o texto REPLAY (where = best|cursor|index; value = "
              "velocidade)",
    "end_fade": "escurece/abaixa o som no final (value = segundos; action off tira)",
    "slowmo": "câmera lenta com zoom de impacto (value = velocidade, ex. 0.5)",
    "slowmo_off": "tira câmera lenta e zoom",
    "freeze": "congela o quadro (value = segundos)",
    "freeze_off": "tira os quadros congelados",
    "zoom": "zoom nos clipes (value = 1.0–3.0)",
    "speed": "velocidade dos clipes (value = 0.1–8)",
    "cut_range": "apaga um trecho do vídeo (value = início, value2 = fim, em segundos do vídeo editado)",
    "split": "divide o clipe no cursor (ou em value segundos)",
    "delete_clip": "apaga clipe(s)",
    "mute_clip": "tira o som do(s) clipe(s) (action off devolve o som)",
    "clip_volume": "volume do(s) clipe(s) (value = 0–2)",
    "clip_look": "cor só de um clipe (param = bright|contrast|sat|bw|flip|reset; action inc/dec/off; where)",
    "clip_fade": "som do clipe entra ou sai aos poucos (param = in|out|both; value = segundos; action off tira)",
    "trim": "apara a ponta do clipe até o cursor (param = start tira o que vem antes; end tira o que vem depois)",
    "hide": "esconde uma área da gravação (param = chat|minimap|killfeed|area; text = blur|pixel|black; action off tira)",
    "save_version": "guarda uma versão da edição para voltar depois (text = nome)",
    "text_add": "texto na tela (text; param = title|hype|lower|cta; value = duração; value2 = instante)",
    "text_remove": "apaga os textos",
    "hook": "frase de gancho dos cortes verticais (text; action off tira)",
    "sfx_add": "efeito sonoro (param = whoosh|impact|riser|pop|ding)",
    "sfx_remove": "apaga efeitos sonoros colocados à mão",
    "captions": "legendas automáticas (text = idioma pt|en|es; action off tira)",
    "burn_captions": "grava a legenda no vídeo principal (action off: só o .srt)",
    "layout": "enquadramento dos cortes verticais (param = crop|blur|split)",
    "export_settings": "exportação (param = resolution|fps|quality; value/text)",
    "end_screen": "tela final do YouTube (value = segundos; action off tira)",
    "shorts_regen": "refaz os cortes verticais (value = quantos por plataforma)",
    "logo": "logo (action on/off/inc/dec; param = pos|size|opacity; text = tl|tr|bl|br)",
    "export": "exporta (scope = o que exportar)",
    "tighten": "ritmo: tira as partes paradas antes e depois de cada lance (param = start|middle|end|all; "
               "action dec = deixa menos corrido; value 2 = mais forte)",
    "style": "estilo pronto (param = trailer|dynamic|calm|pro|retro|dark|funny|viral)",
}


def _id() -> str:
    return uuid.uuid4().hex[:8]


def _num(v: Any, lo: float, hi: float, default: float) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return default if x != x else min(hi, max(lo, x))


def _cap(s: str) -> str:
    """Primeira letra maiúscula sem mexer no resto ("corte TikTok" -> "Corte TikTok")."""
    return s[:1].upper() + s[1:]


def fmt_time(t: float) -> str:
    t = max(0.0, float(t))
    m, s = divmod(int(round(t)), 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_num(x: float, nd: int = 2) -> str:
    s = f"{x:.{nd}f}".rstrip("0").rstrip(".")
    return s.replace(".", ",")


# ---------------------------------------------------------------------------
# Validação (o que vem da IA passa por aqui também)
# ---------------------------------------------------------------------------

def clean_op(o: Any) -> dict | None:
    if not isinstance(o, dict) or o.get("op") not in OPS:
        return None
    out: dict = {"op": o["op"]}
    for k, allowed in (("scope", SCOPES), ("where", WHERES), ("action", ACTIONS), ("platform", SHORT_PLATFORMS)):
        if o.get(k) in allowed:
            out[k] = o[k]
    for k in ("value", "value2"):
        v = o.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) < 1e7:
            out[k] = float(v)
    if isinstance(o.get("index"), (int, float)) and not isinstance(o.get("index"), bool):
        out["index"] = int(o["index"])
    for k in ("param", "text"):
        if isinstance(o.get(k), str) and o[k].strip():
            out[k] = o[k].strip()[:200]
    return out


# ---------------------------------------------------------------------------
# Contexto e sequências
# ---------------------------------------------------------------------------

@dataclass
class Ctx:
    target: str = "main"                 # sequência aberta no editor ("main" ou id do corte)
    t: float = 0.0                       # cursor, no tempo do vídeo editado
    sel: str | None = None               # clipe selecionado
    analysis: Callable[[], Any] | None = None   # carrega a análise (só para refazer a pré-edição)


@dataclass
class Outcome:
    done: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    jobs: list[dict] = field(default_factory=list)
    client: list[str] = field(default_factory=list)
    changed: set[str] = field(default_factory=set)     # sequências cujos clipes mudaram ("main" / id)


@dataclass
class Seq:
    sid: str
    owner: dict
    key: str          # "timeline" ou "clips"
    short: dict | None

    @property
    def clips(self) -> list[dict]:
        return self.owner.setdefault(self.key, [])

    @clips.setter
    def clips(self, v: list[dict]) -> None:
        self.owner[self.key] = v

    @property
    def name(self) -> str:
        if self.short is None:
            return "vídeo principal"
        plat = PLATFORMS.get(self.short.get("platform", ""), {}).get("label", self.short.get("platform", ""))
        return f"corte {plat}" + (f" “{self.short.get('name')}”" if self.short.get("name") else "")


def _seq(p: dict, sid: str) -> Seq | None:
    if sid == "main":
        return Seq("main", p, "timeline", None)
    s = next((x for x in p.get("shorts") or [] if x.get("id") == sid), None)
    return Seq(sid, s, "clips", s) if s is not None else None


def seqs_for(p: dict, op: dict, ctx: Ctx, default: str = "current") -> list[Seq]:
    scope = op.get("scope") or default
    plat = op.get("platform")
    shorts = [s for s in p.get("shorts") or [] if not plat or s.get("platform") == plat]
    if plat and scope in ("current", "main"):
        scope = "shorts"
    if scope == "current":
        sq = _seq(p, ctx.target)
        return [sq] if sq else [_seq(p, "main")]
    if scope == "main":
        return [_seq(p, "main")]
    if scope == "shorts":
        return [Seq(s["id"], s, "clips", s) for s in shorts]
    return [_seq(p, "main")] + [Seq(s["id"], s, "clips", s) for s in shorts]


def short_seqs(p: dict, op: dict, ctx: Ctx) -> list[Seq]:
    """Operações que só existem nos verticais: o aberto, ou todos se o principal estiver aberto."""
    if not op.get("scope") and not op.get("platform") and ctx.target != "main":
        sq = _seq(p, ctx.target)
        return [sq] if sq else []
    return [s for s in seqs_for(p, {**op, "scope": op.get("scope") or "shorts"}, ctx) if s.short is not None]


def seq_len(clips: list[dict]) -> float:
    return timeline_length(clips)


def out_to_src(clip: dict, u: float) -> float:
    """Instante da origem `u` segundos depois do início do clipe (no vídeo editado)."""
    acc = 0.0
    for pc in clip_pieces(clip):
        L = pc.out_len
        if u <= acc + L + 1e-9:
            return pc.start + max(0.0, u - acc) * pc.speed
        acc += L
    return float(clip["end"])


def locate(clips: list[dict], t: float) -> tuple[int, float] | None:
    """(índice na lista, instante da origem) do que aparece em `t` no vídeo editado."""
    items = sequence(clips)
    if not items:
        return None
    t = max(0.0, min(t, items[-1][2] - 1e-3))
    for c, o0, o1 in items:
        if o0 - 1e-9 <= t < o1:
            return _index(clips, c), out_to_src(c, t - o0)
    c, o0, _ = items[-1]
    return _index(clips, c), float(c["end"])


def _is_image(p: dict, c: dict) -> bool:
    return bool(c.get("media")) and any(m["id"] == c["media"] and m.get("kind") == "image" for m in p.get("library") or [])


def _index(clips: list[dict], c: dict) -> int:
    return next(i for i, k in enumerate(clips) if k is c)


def _kill_times(p: dict) -> list[float]:
    kills = p.get("kills") or []
    own = [float(k["t"]) for k in kills if k.get("own")]
    return sorted(own or [float(k["t"]) for k in kills])


def targets(p: dict, sq: Seq, op: dict, ctx: Ctx, default: str = "cursor") -> list[tuple[int, float | None]]:
    """Clipes (índice, instante da origem ou None) que a operação atinge."""
    clips = sq.clips
    where = op.get("where") or default
    live = [(i, c) for i, c in enumerate(clips) if c.get("enabled", True)]
    if not live:
        return []
    if where == "selected" or (where == "cursor" and ctx.sel and sq.sid == ctx.target):
        i = next((k for k, c in live if c.get("id") == ctx.sel), None)
        if i is not None:
            c = clips[i]
            if where == "selected" or ctx.target != sq.sid:
                return [(i, None)]
            loc = locate(clips, ctx.t)
            return [(i, loc[1] if loc and loc[0] == i else None)]
        where = "cursor"
    if where == "cursor":
        t = ctx.t if sq.sid == ctx.target else 0.0
        loc = locate(clips, t)
        return [loc] if loc else []
    if where == "time":
        loc = locate(clips, float(op.get("value2", op.get("value", 0)) or 0))
        return [loc] if loc else []
    if where == "index":
        k = int(op.get("index") or 1)
        k = k - 1 if k > 0 else len(live) + k
        return [(live[k][0], None)] if 0 <= k < len(live) else []
    if where == "start":
        return [(live[0][0], None)]
    if where == "end":
        return [(live[-1][0], None)]
    if where == "all":
        return [(i, None) for i, c in live if not c.get("freeze")]
    if where == "kills":
        kt = _kill_times(p)
        out = []
        for i, c in live:
            if not is_source(c):
                continue
            inside = [t for t in kt if c["start"] <= t <= c["end"]]
            if inside:
                out.append((i, inside[-1]))     # o último abate do trecho é o clímax
        k = op.get("index")
        if k:
            k = k - 1 if k > 0 else len(out) + k
            out = [out[k]] if 0 <= k < len(out) else []
        return out
    if where == "best":
        n = max(1, min(20, abs(int(op.get("index") or 1))))
        ranked = sorted((ic for ic in live if is_source(ic[1])), key=lambda ic: float(ic[1].get("score", 0)),
                        reverse=True)[:n]
        kt = _kill_times(p)
        out = []
        for i, c in ranked:
            t = c.get("fx_t")
            if t is None:
                inside = [k for k in kt if c["start"] <= k <= c["end"]]
                t = inside[-1] if inside else None
            out.append((i, t))
        return out
    return []


# ---------------------------------------------------------------------------
# Edições de clipe
# ---------------------------------------------------------------------------

def _head(c: dict, end: float, **kw) -> dict:
    """Começo de um clipe dividido (fica com a transição de entrada)."""
    a = {**c, "end": round(end, 3), **kw}
    a.pop("fade_out", None)
    return a


def _rest(c: dict, start: float, **kw) -> dict:
    """Resto de um clipe dividido: continua a imagem, então não herda transição nem fade de entrada."""
    b = {**c, "id": _id(), "start": round(start, 3), **kw}
    for k in ("transition", "transition_dur", "tr_auto", "fade_in"):
        b.pop(k, None)
    return b


IMPACT = {"cs2": (0.5, 0.9, 1.15, 0.2, 0.12), "lol": (0.6, 1.2, 1.06, 0.25, 0.18)}


def _impact(clips: list[dict], i: int, t: float | None, mode: str, speed: float | None = None,
            zoom: float | None = None) -> int:
    """Câmera lenta com zoom de impacto em volta de `t` (mesma regra do botão Impacto). Devolve o índice."""
    c = clips[i]
    sp, secs, zm, ramp, ease = IMPACT.get(mode, (0.5, 1.0, 1.1, 0.2, 0.12))
    if speed:
        sp = min(0.9, max(0.1, speed))
        secs = secs * (0.5 / sp) ** 0.5
    if zoom:
        zm = min(3.0, max(1.0, zoom))
    if t is None:
        t = c.get("fx_t", (c["start"] + c["end"]) / 2)
    t = min(max(float(t), c["start"]), c["end"])
    s0 = max(c["start"], t - 0.25)
    s1 = min(c["end"], s0 + max(0.4, secs))
    fx = {"speed": round(sp, 3), "ramp": ramp, "zoom": round(zm, 3), "zoom_ease": ease}
    if c["end"] - c["start"] > secs + 0.8:
        parts = []
        if s0 - c["start"] >= 0.1:
            parts.append(_head(c, s0, id=_id(), speed=1.0, ramp=0.0, zoom=1.0))
        mid = {**fx, "end": round(s1, 3), "fx_t": round(t, 3)}
        parts.append(_rest(c, s0, **mid) if parts else {**c, "id": _id(), **mid})
        if c["end"] - s1 >= 0.1:
            parts[-1].pop("fade_out", None)
            parts.append(_rest(c, s1, speed=1.0, ramp=0.0, zoom=1.0))
        for pt in parts:
            if pt.get("fx_t") is not None and not (pt["start"] <= pt["fx_t"] <= pt["end"]):
                pt.pop("fx_t", None)
        clips[i:i + 1] = parts
        return i + next(k for k, pt in enumerate(parts) if pt["speed"] != 1.0)
    c.update(fx, fx_t=round(t, 3))
    return i


def _freeze(clips: list[dict], i: int, t: float | None, hold: float, zoom: float = 1.15) -> int:
    c = clips[i]
    if t is None:
        t = c.get("fx_t", (c["start"] + c["end"]) / 2)
    t = min(max(float(t), c["start"]), max(c["start"], c["end"] - FREEZE_SPAN))
    f = {"id": _id(), "start": round(t, 3), "end": round(t + FREEZE_SPAN, 3), "freeze": True, "hold": round(hold, 2),
         "speed": 1.0, "ramp": 0.0, "zoom": zoom, "zoom_ease": 0.0, "enabled": True, "label": "Congelado",
         "kind": "freeze", "score": 0.0, "group": _id(), "kills": 0,
         "zoom_x": c.get("zoom_x", 0.5), "zoom_y": c.get("zoom_y", 0.5),
         **{k: c[k] for k in ("media", "bright", "contrast", "sat", "flip") if k in c}}
    if t - c["start"] < 0.1:
        clips.insert(i, f)
        return i
    if c["end"] - t < 0.1:
        clips.insert(i + 1, f)
        return i + 1
    a, b = _head(c, t), _rest(c, t)
    if c.get("fx_t") is not None:
        if c["fx_t"] < t:
            b.pop("fx_t", None)
        else:
            a.pop("fx_t", None)
    clips[i:i + 1] = [a, f, b]
    return i + 1


def _split(clips: list[dict], i: int, t: float) -> bool:
    c = clips[i]
    if c.get("freeze") or not (c["start"] + 0.1 < t < c["end"] - 0.1):
        return False
    a, b = _head(c, t), _rest(c, t)
    if c.get("fx_t") is not None:
        if c["fx_t"] < t:
            b.pop("fx_t", None)
        else:
            a.pop("fx_t", None)
    clips[i:i + 1] = [a, b]
    return True


def cut_range(clips: list[dict], a: float, b: float) -> list[dict]:
    """Tira o trecho [a, b) do vídeo editado (tempos de saída)."""
    out: list[dict] = []
    t = 0.0
    for c in clips:
        if not c.get("enabled", True):
            out.append(c)
            continue
        L = clip_out_length(c)
        o0, o1 = t, t + L
        t = o1
        if L <= 0 or o1 <= a or o0 >= b:
            out.append(c)
            continue
        if c.get("freeze") or (a <= o0 and o1 <= b):
            continue
        if o0 < a and o1 > b:
            s_a, s_b = out_to_src(c, a - o0), out_to_src(c, b - o0)
            first, second = _head(c, s_a), _rest(c, s_b)
            out += [x for x in (first, second) if x["end"] - x["start"] >= 0.1]
        elif o0 < a:
            c2 = {**c, "end": round(out_to_src(c, a - o0), 3)}
            if c2["end"] - c2["start"] >= 0.1:
                out.append(c2)
        else:
            c2 = {**c, "start": round(out_to_src(c, b - o0), 3)}
            if c2["end"] - c2["start"] >= 0.1:
                out.append(c2)
    for c in out:
        if c.get("fx_t") is not None and not (c["start"] <= c["fx_t"] <= c["end"]):
            c.pop("fx_t", None)
    return out


def ripple(owner: dict, a: float, b: float) -> None:
    """Textos e efeitos depois de um trecho apagado andam junto com o vídeo."""
    d = b - a
    for key in ("texts", "overlays"):
        items = []
        for t in owner.get(key) or []:
            if t["start"] >= b:
                items.append({**t, "start": round(t["start"] - d, 3), "end": round(t["end"] - d, 3)})
            elif t["end"] <= a:
                items.append(t)
            elif t["start"] < a:
                items.append({**t, "end": round(max(t["start"] + 0.1, a + max(0.0, t["end"] - b)), 3)})
            elif t["end"] > b:
                items.append({**t, "start": round(a, 3), "end": round(a + t["end"] - b, 3)})
        if key in owner or items:
            owner[key] = [t for t in items if t["end"] - t["start"] >= 0.1]
    marks = []
    for m in owner.get("sfx_marks") or []:
        if m["t"] >= b:
            marks.append({**m, "t": round(m["t"] - d, 3)})
        elif m["t"] < a:
            marks.append(m)
    if "sfx_marks" in owner or marks:
        owner["sfx_marks"] = marks


def fit_clips(clips: list[dict], target: float, src_dur: float) -> None:
    """Encurta/alonga todos os clipes na mesma proporção, em volta do lance de cada um."""
    for _ in range(10):
        cur = seq_len(clips)
        if cur <= 0 or abs(cur - target) <= 0.1:
            return
        k = target / cur
        for c in clips:
            if not c.get("enabled", True) or not is_source(c):
                continue
            L = c["end"] - c["start"]
            nl = max(0.5, L * k)
            anchor = c.get("fx_t", (c["start"] + c["end"]) / 2)
            frac = (anchor - c["start"]) / L if L > 0 else 0.5
            s = anchor - frac * nl
            e = s + nl
            if s < 0:
                s, e = 0.0, min(src_dur, nl)
            if e > src_dur:
                s, e = max(0.0, src_dur - nl), src_dur
            c["start"], c["end"] = round(s, 3), round(e, 3)
            if c.get("fx_t") is not None and not (c["start"] <= c["fx_t"] <= c["end"]):
                c.pop("fx_t", None)


# ---------------------------------------------------------------------------
# Aplicação
# ---------------------------------------------------------------------------

def _step(cur: float, action: str, value: float | None, step: float, lo: float, hi: float,
          default: float, mult: bool = False) -> float:
    if action == "off":
        return lo if mult else default
    if action == "set" and value is not None:
        return min(hi, max(lo, value))
    if action == "on":
        return min(hi, max(lo, value if value is not None else default))
    k = 1.0
    if value is not None and action in ("inc", "dec") and 0 < value <= 5:
        k = value          # intensidade (0,5 = um pouco; 2 = muito)
    if mult:
        f = step ** k
        nv = cur * f if action == "inc" else cur / f
        if action == "inc" and cur <= 0.01:
            nv = default * 0.6
    else:
        nv = cur + step * k if action == "inc" else cur - step * k
    return round(min(hi, max(lo, nv)), 4)


def _color_preset(p: dict, k: str) -> dict:
    auto = p.get("color_auto") or {}
    look = p.get("color_look") or dict(NEUTRAL_COLOR)
    base = autoedit.combine_color(auto, look)
    neutral = dict(NEUTRAL_COLOR)
    clamp = lambda x, lo, hi: min(hi, max(lo, x))  # noqa: E731
    if k == "auto":
        c = {**neutral, **base}
    elif k == "neutral":
        c = {**neutral, "black": auto.get("black", 0), "white": auto.get("white", 1),
             "gamma": clamp(auto.get("gamma", 1), 0.8, 1.4), "sharpen": 0.2}
    elif k == "vivid":
        c = {**neutral, **base, "saturation": clamp(base.get("saturation", 1) * 1.15, 0, 3),
             "contrast": clamp(base.get("contrast", 1) * 1.04, 0.3, 2.5), "sharpen": max(0.4, base.get("sharpen", 0))}
    elif k == "punchy":
        c = {**neutral, **base, "contrast": clamp(base.get("contrast", 1) * 1.12, 0.3, 2.5),
             "gamma": clamp(base.get("gamma", 1) * 1.05, 0.3, 3), "saturation": clamp(base.get("saturation", 1) * 1.08, 0, 3),
             "sharpen": 0.6}
    elif k == "soft":
        c = {**neutral, **base, "contrast": clamp(base.get("contrast", 1) * 0.92, 0.3, 2.5),
             "saturation": clamp(base.get("saturation", 1) * 0.92, 0, 3), "sharpen": 0.15}
    elif k == "bw":
        c = {**(p.get("color") or neutral), "saturation": 0.0, "vibrance": 0.0}
    else:   # original
        c = neutral
    old = p.get("color") or {}
    for key in ("lut", "lut_mix"):
        if key in old:
            c[key] = old[key]
    return c


def apply_ops(p: dict, ops: list[dict], ctx: Ctx) -> Outcome:
    out = Outcome()
    for raw in ops:
        op = clean_op(raw)
        if op is None:
            continue
        cuts = {k: joint_keys(clips) for k, clips in _sequences(p)}
        try:
            fn = _HANDLERS[op["op"]]
            fn(p, op, ctx, out)
        except CommandError as exc:
            out.failed.append(str(exc))
        for k, clips in _sequences(p):          # um corte novo não nasce seco: segue o estilo das emendas
            if k in cuts:
                smooth_new(clips, cuts[k], joins_of(p)["style"] if k == "main" else "dinamico")
    return out


def _sequences(p: dict) -> list[tuple[str, list[dict]]]:
    return [("main", p.get("timeline") or []), *((s.get("id") or "", s.get("clips") or []) for s in p.get("shorts") or [])]


class CommandError(Exception):
    pass


def _need_ready_clips(sq: Seq) -> None:
    if not any(c.get("enabled", True) for c in sq.clips):
        raise CommandError(f"O {sq.name} não tem clipes.")


def h_undo(p, op, ctx, out):
    out.client.append("undo")


def h_redo(p, op, ctx, out):
    out.client.append("redo")


def _analysis(ctx: Ctx):
    if ctx.analysis is None:
        raise CommandError("Não consegui carregar a análise do vídeo para refazer a pré-edição.")
    return ctx.analysis()


def _reedit(p: dict, ctx: Ctx, mode: str, fmt: str | None, duration: float, shorts_count: int | None = None,
            only_timeline: bool = False, only_shorts: bool = False) -> dict:
    a = _analysis(ctx)
    opts = p.get("options") or {}
    count = int(opts.get("shorts_count", 3) if shorts_count is None else shorts_count)
    edit = autoedit.auto_edit(a, mode, duration, fmt, count, markers=p.get("markers") or [],
                              tiktok60=bool(opts.get("tiktok60")), info=p.get("source"))
    if only_timeline:
        p["timeline"] = edit["timeline"]
        if (p.get("joins") or {}).get("user"):       # emendas escolhidas à mão continuam valendo
            apply_joins(p["timeline"], joins_of(p)["style"])
        else:
            p["joins"] = edit["joins"]
        p["target_duration"] = edit["target_duration"]
        p["warnings"] = edit["warnings"]
        p["options"] = {**opts, "duration": edit["target_duration"]}
    elif only_shorts:
        p["shorts"] = edit["shorts"]
        p["options"] = {**opts, "shorts_count": count}
    else:
        autoedit.apply_edit(p, edit)
        p["options"] = {**opts, "mode": mode, "format": edit["format"], "duration": edit["target_duration"],
                        "shorts_count": count}
    return edit


def h_duration(p, op, ctx, out):
    src_dur = float(p["source"]["duration"])
    for sq in seqs_for(p, op, ctx):
        cur = seq_len(sq.clips)
        v = op.get("value")
        action = op.get("action") or "set"
        if action == "set" and v is None:
            raise CommandError("Diga a duração, por exemplo: “deixa com 3 minutos”.")
        if action in ("inc", "dec") and (v is None or v <= 5):
            k = (1.25 if action == "inc" else 0.8) ** (v or 1)
            target = cur * k
        elif action in ("inc", "dec"):
            target = cur + v if action == "inc" else cur - v
        else:
            target = float(v)
        if sq.short is None:
            target = max(5.0, min(src_dur, target))
            if abs(target - cur) < 0.5:
                out.done.append(f"O vídeo principal já tem {fmt_time(cur)}.")
                continue
            _reedit(p, ctx, p.get("mode", "free"), p.get("format"), target, only_timeline=True)
            out.changed.add("main")
            got = seq_len(p["timeline"])
            out.done.append(f"Vídeo principal refeito com {fmt_time(got)} (antes {fmt_time(cur)}), com os melhores lances "
                            "para essa duração.")
        else:
            lo = 5.0
            target = max(lo, min(180.0, target))
            fit_clips(sq.clips, target, src_dur)
            out.changed.add(sq.sid)
            out.done.append(f"{_cap(sq.name)}: {fmt_time(seq_len(sq.clips))} (antes {fmt_time(cur)}).")
            lo_r, hi_r, _ideal = short_rule(get_profile(p.get("mode", "free")), sq.short.get("platform", "tiktok"))
            if not lo_r - 0.5 <= target <= hi_r + 0.5:
                out.done.append(f"Atenção: o que funciona para esse jogo nessa plataforma é {fmt_num(lo_r, 0)}–"
                                f"{fmt_num(hi_r, 0)} s.")


def h_mode(p, op, ctx, out):
    mode = op.get("param") or p.get("mode", "free")
    if mode not in PROFILES:
        raise CommandError("Modo desconhecido: use livre, LoL ou CS2.")
    prof = get_profile(mode)
    fmt_key = None
    want = (op.get("text") or "").lower()
    for f in prof.formats:
        if want and (want == f.key or want in f.label.lower()):
            fmt_key = f.key
    if fmt_key is None:
        fmt_key = p.get("format") if mode == p.get("mode") else None
    fmt = prof.get_format(fmt_key)
    dur = float(op["value"]) if op.get("value") else (
        p.get("target_duration") if mode == p.get("mode") and fmt.key == p.get("format") else fmt.ideal_s)
    dur = max(5.0, min(float(p["source"]["duration"]), float(dur)))
    _reedit(p, ctx, mode, fmt.key, dur)
    out.changed.update(["main", *[s["id"] for s in p.get("shorts") or []]])
    out.done.append(f"Pré-edição refeita: {prof.label} · {fmt.label} · {fmt_time(dur)}. Cor e áudio voltaram ao padrão "
                    "do modo (música e faixas ficam).")


def h_color(p, op, ctx, out):
    param = op.get("param")
    if param not in COLOR_PARAMS:
        raise CommandError("Não sei qual ajuste de cor mudar (brilho, contraste, saturação, temperatura, nitidez...).")
    step, lo, hi, name = COLOR_PARAMS[param]
    c = p.setdefault("color", dict(NEUTRAL_COLOR))
    cur = float(c.get(param, NEUTRAL_COLOR.get(param, 0.0)))
    action = op.get("action") or ("set" if op.get("value") is not None else "inc")
    v = op.get("value")
    if action == "set" and v is not None and param in ("contrast", "saturation", "gamma") and v > 5:
        v = 1 + v / 100       # "contraste 20%" -> 1,2
    nv = _step(cur, action, v, step, lo, hi, NEUTRAL_COLOR.get(param, 0.0))
    c[param] = nv
    arrow = "↑" if nv > cur else "↓" if nv < cur else "="
    out.done.append(f"Cor: {name} {arrow} ({fmt_num(cur)} → {fmt_num(nv)}).")


def h_color_preset(p, op, ctx, out):
    k = op.get("param") or "auto"
    if k not in COLOR_PRESETS:
        raise CommandError("Predefinição de cor desconhecida.")
    p["color"] = _color_preset(p, k)
    out.done.append(f"Cor: {COLOR_PRESETS[k]}.")


def h_audio(p, op, ctx, out):
    param = op.get("param")
    if param not in AUDIO_PARAMS:
        raise CommandError("Não sei qual som mudar (jogo, voz, música, efeitos...).")
    step, lo, hi, dflt, name = AUDIO_PARAMS[param]
    a = p.setdefault("audio", {})
    prof_default = get_profile(p.get("mode", "free")).audio.get(param, dflt)
    cur = float(a.get(param, prof_default if prof_default is not None else dflt))
    action = op.get("action") or "inc"
    v = op.get("value")
    if param == "loudness":
        nv = _step(cur, action, v, step, lo, hi, -14.0)
        if action == "off":
            nv = -14.0
        a[param] = nv
        if p.get("shorts"):
            a["short_loudness"] = nv
        out.done.append(f"Volume final {fmt_num(cur, 1)} → {fmt_num(nv, 1)} LUFS (o YouTube e o TikTok normalizam perto "
                        "de -14: acima disso o app abaixa de volta).")
        return
    if action == "set" and v is not None and v > 4:
        v = v / 100           # "música em 30%" -> 0,3
    on_default = (float(prof_default or 0) or 0.5) if param == "sfx" else dflt
    nv = _step(cur, action, v, step, lo, hi, on_default, mult=True)
    if action == "off":
        nv = 0.0
    a[param] = round(nv, 3)
    if param == "music_volume" and not p.get("music") and nv > 0:
        out.done.append("Ainda não há música no projeto: envie uma na aba Áudio (o volume já fica ajustado).")
    if param == "sfx" and action == "off":
        for sq in seqs_for(p, op, ctx, "all"):
            sq.owner["sfx_marks"] = [m for m in sq.owner.get("sfx_marks") or [] if m.get("voice")]
        out.done.append("Efeitos sonoros desligados (os automáticos e os colocados à mão).")
        return
    pct = lambda x: f"{round(x * 100)}%"  # noqa: E731
    out.done.append(f"Áudio: {name} {pct(cur)} → {pct(nv)}.")


def h_beatsync(p, op, ctx, out):
    m = p.get("music")
    if not m or not m.get("beats"):
        raise CommandError("Envie uma música primeiro (aba Áudio) para encaixar os cortes na batida.")
    off = float((p.get("audio") or {}).get("music_offset", 0) or 0)
    dur = float(p["source"]["duration"])
    for sq in seqs_for(p, op, ctx):
        n = beats.snap_to_beats(sq.clips, m["beats"], off, 0.35, dur)
        out.changed.add(sq.sid)
        out.done.append(f"{_cap(sq.name)}: {n} corte(s) encaixado(s) na batida.")


def _joints(clips: list[dict]) -> list[int]:
    """Índices dos clipes que começam num corte de verdade (a imagem muda de lugar)."""
    live = [i for i, c in enumerate(clips) if c.get("enabled", True)]
    return [i for a, i in zip(live, live[1:]) if not same_image(clips[a], clips[i])]


def h_transition(p, op, ctx, out):
    kind = op.get("param") or ("cut" if op.get("action") == "off" else None)
    if kind is None and op.get("action") in ("inc", "dec"):       # "transições mais lentas"
        k = 1.5 if op["action"] == "inc" else 1 / 1.5
        n = 0
        for sq in seqs_for(p, op, ctx):
            for c in sq.clips:
                if c.get("transition") and c.get("enabled", True):
                    d = float(c.get("transition_dur") or TRANSITION_DEFAULT.get(c["transition"], 0.4))
                    c["transition_dur"] = round(min(2.0, max(0.1, d * k)), 3)
                    n += 1
            out.changed.add(sq.sid)
        if not n:
            raise CommandError("Ainda não há transições nesse vídeo (experimente “emendas mais suaves”).")
        out.done.append(f"Transições mais {'longas' if k > 1 else 'curtas'} em {n} corte(s).")
        return
    if kind is None:
        kind = {"cs2": "flash", "lol": "flash"}.get(p.get("mode"), "dissolve")
    if kind not in TRANSITIONS:
        raise CommandError("Transição desconhecida. As que existem: " + ", ".join(TRANSITIONS.values()) + ".")
    d = op.get("value")
    dur = round(min(2.0, max(0.05, d if d else TRANSITION_DEFAULT.get(kind, 0.4))), 3)
    for sq in seqs_for(p, op, ctx):
        clips = sq.clips
        _need_ready_clips(sq)
        where = op.get("where") or "all"
        if where == "all":     # entre clipes: o primeiro só ganha transição se for pedido
            idx = [i for i, c in enumerate(clips) if c.get("enabled", True)]
            if kind != "cut":
                idx = _joints(clips) or idx[1:]
        else:
            idx = [i for i, _t in targets(p, sq, op, ctx)]
        n = 0
        for i in idx:
            n += kind != "cut" or bool(clips[i].get("transition"))
            set_transition(clips[i], kind, dur)
        out.changed.add(sq.sid)
        if kind == "cut":
            out.done.append(f"{_cap(sq.name)}: {n} transição(ões) trocada(s) por corte seco.")
        else:
            out.done.append(f"{_cap(sq.name)}: {TRANSITIONS[kind]} ({fmt_num(dur)} s) em {n} corte(s).")


def h_joins(p, op, ctx, out):
    style = op.get("param") if op.get("param") in JOIN_STYLES else None
    if style is None:
        style = "seco" if op.get("action") in ("off", "dec") else "suave"
    st = JOIN_STYLES[style]
    audio = _num(op.get("value"), 0.0, 1.5, st.audio)
    n = 0
    seqs = seqs_for(p, op, ctx)
    for sq in seqs:
        n += apply_joins(sq.clips, style)
        out.changed.add(sq.sid)
    p["joins"] = {"style": style, "audio": round(audio, 3), "user": True}
    which = seqs[0].name if len(seqs) == 1 else f"{len(seqs)} vídeos"
    what = f"{n} corte(s) com transição nova" if n else "as transições já eram essas"
    out.done.append(f"Emendas {JOIN_NAMES[style]} no {which}: {what}, e o som de um clipe se mistura com o do outro por "
                    f"{fmt_num(audio)} s." if len(seqs) == 1 else
                    f"Emendas {JOIN_NAMES[style]} em {which}: {what}, com {fmt_num(audio)} s de mistura no som.")


def h_replay(p, op, ctx, out):
    sp = op.get("value")
    sp = min(0.9, max(0.2, sp / 100 if sp > 1 else sp)) if sp else 0.5
    n = 0
    for sq in seqs_for(p, op, ctx):
        _need_ready_clips(sq)
        if op.get("where"):
            tg = targets(p, sq, op, ctx)
        else:           # o lance do cursor, se ele tem um abate por perto; senão, o melhor do vídeo
            tg = targets(p, sq, {**op, "where": "best"}, ctx)
        for i, t in sorted(tg, key=lambda x: x[0], reverse=True)[:3]:
            c = sq.clips[i]
            if c.get("freeze") or _is_image(p, c):
                continue
            t = float(t if t is not None else c.get("fx_t", (c["start"] + c["end"]) / 2))
            # o lance pode estar dividido (câmera lenta): o replay entra depois do último pedaço dele
            last = i
            while last + 1 < len(sq.clips) and contiguous(sq.clips[last], sq.clips[last + 1]):
                last += 1
            limit = float(p["source"]["duration"]) if not c.get("media") else c["end"]
            a, b = max(0.0, t - 1.1), min(limit, t + 0.7)
            if b - a < 0.4:
                continue
            r = {"id": _id(), "start": round(a, 3), "end": round(b, 3), "speed": round(sp, 3), "ramp": 0.0,
                 "zoom": 1.12, "zoom_ease": 0.3, "enabled": True, "label": "Replay", "kind": "replay",
                 "score": 0.0, "group": _id(), "kills": 0, "fx_t": round(t, 3), "transition": "whip",
                 "transition_dur": 0.3, **({"media": c["media"]} if c.get("media") else {})}
            sq.clips.insert(last + 1, r)
            at, L = _out_time(sq.clips, last + 1, None), clip_out_length(r)
            nxt = next((x for x in sq.clips[last + 2:] if x.get("enabled", True)), None)
            if nxt is not None and not nxt.get("transition"):
                set_transition(nxt, "whip", 0.3)
            ripple_insert(sq.owner, at, L)
            vert = sq.short is not None
            sq.owner.setdefault("texts", []).append(
                {"id": _id(), "text": "REPLAY", "start": round(at + 0.15, 2), "end": round(at + L - 0.1, 2),
                 "x": 0.5 if vert else 0.14, "y": 0.3 if vert else 0.1, "size": 0.06, "color": "#FFE500",
                 "box_color": "#000000", "style": "box", "anim": "fade"})
            n += 1
        if n:
            out.changed.add(sq.sid)
    if not n:
        raise CommandError("Não achei o lance para repetir (ponha o cursor nele ou diga “replay do melhor lance”).")
    out.done.append(f"Replay em câmera lenta ({fmt_num(sp)}x) depois de {n} lance(s).")


def h_clip_look(p, op, ctx, out):
    param = op.get("param") or "bright"
    if param not in (*CLIP_LOOK, "bw", "flip", "reset"):
        raise CommandError("No clipe dá para mudar brilho, contraste, saturação, preto e branco e espelhar.")
    n = 0
    for sq in seqs_for(p, op, ctx):
        for i, _t in targets(p, sq, op, ctx, default="cursor"):
            c = sq.clips[i]
            if param == "reset" or (param == "bw" and op.get("action") == "off"):
                for k in ("bright", "contrast", "sat", "flip") if param == "reset" else ("sat",):
                    c.pop(k, None)
            elif param == "bw":
                c["sat"] = 0.0
            elif param == "flip":
                if c.get("flip") or op.get("action") == "off":
                    c.pop("flip", None)
                else:
                    c["flip"] = "h"
            else:
                step, lo, hi, dflt, _name = CLIP_LOOK[param]
                v = _step(float(c.get(param, dflt)), op.get("action") or "inc", op.get("value"), step, lo, hi, dflt)
                c[param] = v
            n += 1
        out.changed.add(sq.sid)
    if not n:
        raise CommandError("Não achei o clipe.")
    name = {"bw": "preto e branco", "flip": "espelhado", "reset": "cor do clipe de volta ao normal"}.get(param) \
        or CLIP_LOOK[param][4] + (" menor" if op.get("action") == "dec" else " maior" if op.get("action") != "off" else " normal")
    out.done.append(f"Só neste clipe: {name}." if n == 1 else f"{_cap(name)} em {n} clipes.")


def h_clip_fade(p, op, ctx, out):
    side = op.get("param") if op.get("param") in ("in", "out", "both") else "both"
    d = round(min(10.0, max(0.1, op.get("value") or 0.8)), 2)
    n = 0
    for sq in seqs_for(p, op, ctx):
        for i, _t in targets(p, sq, op, ctx, default="cursor"):
            for k, on in (("fade_in", side in ("in", "both")), ("fade_out", side in ("out", "both"))):
                if on:
                    sq.clips[i].pop(k, None)
                    if op.get("action") != "off":
                        sq.clips[i][k] = d
            n += 1
        out.changed.add(sq.sid)
    if not n:
        raise CommandError("Não achei o clipe.")
    what = {"in": "entra", "out": "sai", "both": "entra e sai"}[side]
    out.done.append("O som do clipe voltou ao normal." if op.get("action") == "off" else
                    f"O som {what} aos poucos ({fmt_num(d)} s) em {n} clipe(s).")


def h_trim(p, op, ctx, out):
    sq = seqs_for(p, op, ctx)[0]
    loc = locate(sq.clips, ctx.t if sq.sid == ctx.target else 0.0)
    if not loc:
        raise CommandError("Ponha o cursor dentro do clipe que quer aparar.")
    i, t = loc
    c = sq.clips[i]
    side = "end" if op.get("param") == "end" else "start"
    if c.get("freeze") or not (c["start"] + 0.05 < t < c["end"] - 0.05):
        raise CommandError("Ponha o cursor dentro do clipe (longe das pontas) para aparar.")
    o0 = next(o for x, o, _e in sequence(sq.clips) if x is c)
    L0 = clip_out_length(c)
    if side == "start":
        c["start"] = round(t, 3)
        cut = L0 - clip_out_length(c)
        ripple(sq.owner, o0, o0 + cut)
    else:
        c["end"] = round(t, 3)
        L1 = clip_out_length(c)
        ripple(sq.owner, o0 + L1, o0 + L0)
        cut = L0 - L1
    if c.get("fx_t") is not None and not (c["start"] <= c["fx_t"] <= c["end"]):
        c.pop("fx_t", None)
    out.changed.add(sq.sid)
    out.done.append(f"Clipe aparado: tirei {fmt_num(cut, 1)} s do {'começo' if side == 'start' else 'fim'}.")


def h_hide(p, op, ctx, out):
    area = op.get("param") if op.get("param") in HIDE_AREAS else "area"
    label, boxes = HIDE_AREAS[area]
    if op.get("action") == "off":
        old = p.get("masks") or []
        p["masks"] = [m for m in old if op.get("param") in HIDE_AREAS and m.get("label") != area]
        out.done.append(f"{len(old) - len(p['masks'])} área(s) escondida(s) voltaram a aparecer.")
        return
    kind = op.get("text") if op.get("text") in HIDE_KINDS else "blur"
    x, y, w, h = boxes.get(p.get("mode", "free"), boxes["free"])
    masks = [m for m in p.get("masks") or [] if area == "area" or m.get("label") != area]
    p["masks"] = [*masks, {"id": _id(), "x": x, "y": y, "w": w, "h": h, "kind": kind, "enabled": True, "label": area}]
    out.client.append("mask")
    out.done.append(f"{_cap(label)} {HIDE_KINDS[kind]} em todos os vídeos. "
                    "Confira na prévia: arraste a caixa se o seu HUD fica em outro lugar.")


def h_save_version(p, op, ctx, out):
    name = (op.get("text") or "").strip()[:80] or "Versão salva"
    out.jobs.append({"kind": "version", "name": name})
    out.done.append(f"Versão “{name}” guardada. Para voltar a ela, abra Versões no topo da tela.")


def h_end_fade(p, op, ctx, out):
    e = p.setdefault("export", {})
    a = p.setdefault("audio", {})
    if op.get("action") == "off":
        e["fade_out_video"] = 0.0
        a["fade_out"] = 0.0
        out.done.append("Final sem escurecer (corte seco no fim).")
        return
    d = round(min(5.0, max(0.2, op.get("value") or 1.5)), 2)
    e["fade_out_video"] = d
    a["fade_out"] = min(10.0, d + 0.5)
    out.done.append(f"O vídeo principal termina escurecendo em {fmt_num(d)} s, com o som abaixando junto.")


def h_slowmo(p, op, ctx, out):
    mode = p.get("mode", "free")
    speed = op.get("value") if op.get("value") and op["value"] < 1 else None
    if op.get("value") and op["value"] > 1:      # "30%" -> 0,3
        speed = op["value"] / 100 if op["value"] <= 90 else None
    total = 0
    for sq in seqs_for(p, op, ctx):
        _need_ready_clips(sq)
        tg = targets(p, sq, op, ctx, default="kills" if _kill_times(p) else "best")
        if not tg and op.get("where") in (None, "kills"):
            tg = targets(p, sq, {**op, "where": "best"}, ctx)
        for i, t in sorted(tg, key=lambda x: x[0], reverse=True):
            if sq.clips[i].get("freeze") or _is_image(p, sq.clips[i]):
                continue
            _impact(sq.clips, i, t, mode, speed)
            total += 1
        if tg:
            out.changed.add(sq.sid)
    if not total:
        raise CommandError("Não achei onde colocar a câmera lenta (ponha o cursor no lance ou diga “nos abates”).")
    sp = fmt_num(speed or IMPACT.get(mode, (0.5,))[0])
    out.done.append(f"Câmera lenta ({sp}x) com zoom de impacto em {total} lance(s).")


def h_slowmo_off(p, op, ctx, out):
    n = 0
    for sq in seqs_for(p, op, ctx):
        for i, _t in targets(p, sq, op, ctx, default="all"):
            c = sq.clips[i]
            if abs(float(c.get("speed", 1)) - 1) > 1e-6 or float(c.get("zoom", 1)) > 1:
                c.update(speed=1.0, ramp=0.0, zoom=1.0, zoom_ease=0.0)
                n += 1
        out.changed.add(sq.sid)
    out.done.append(f"Câmera lenta e zoom tirados de {n} clipe(s)." if n else "Não havia câmera lenta nesses clipes.")


def h_freeze(p, op, ctx, out):
    hold = round(min(10.0, max(0.1, op.get("value") or 1.5)), 2)
    n = 0
    for sq in seqs_for(p, op, ctx):
        _need_ready_clips(sq)
        tg = targets(p, sq, op, ctx, default="cursor")
        for i, t in sorted(tg, key=lambda x: x[0], reverse=True)[:8]:
            if sq.clips[i].get("freeze"):
                continue
            _freeze(sq.clips, i, t, hold)
            n += 1
        if tg:
            out.changed.add(sq.sid)
    if not n:
        raise CommandError("Não achei onde congelar (ponha o cursor no momento).")
    out.done.append(f"Quadro congelado por {fmt_num(hold)} s com zoom leve em {n} ponto(s).")


def h_freeze_off(p, op, ctx, out):
    n = 0
    for sq in seqs_for(p, op, ctx):
        before = len(sq.clips)
        sq.clips = [c for c in sq.clips if not c.get("freeze")]
        n += before - len(sq.clips)
        out.changed.add(sq.sid)
    out.done.append(f"{n} quadro(s) congelado(s) tirado(s).")


def h_zoom(p, op, ctx, out):
    n = 0
    for sq in seqs_for(p, op, ctx):
        tg = targets(p, sq, op, ctx, default="cursor" if op.get("action") != "off" else "all")
        for i, _t in tg:
            c = sq.clips[i]
            cur = float(c.get("zoom", 1.0))
            action = op.get("action") or ("set" if op.get("value") else "inc")
            v = op.get("value")
            if v is not None and v > 3:
                v = 1 + v / 100          # "zoom de 30%" -> 1,3
            nv = _step(cur, action, v, 0.1, 1.0, 3.0, 1.2)
            if action == "off":
                nv = 1.0
            if action == "inc" and cur <= 1.0 and v is None:
                nv = 1.2
            c["zoom"] = round(nv, 3)
            if nv > 1 and not c.get("zoom_ease"):
                c["zoom_ease"] = 0.15
            n += 1
        if tg:
            out.changed.add(sq.sid)
    if not n:
        raise CommandError("Não achei o clipe para o zoom.")
    out.done.append(f"Zoom ajustado em {n} clipe(s).")


def h_speed(p, op, ctx, out):
    n = 0
    for sq in seqs_for(p, op, ctx):
        tg = targets(p, sq, op, ctx, default="cursor")
        for i, _t in tg:
            c = sq.clips[i]
            if c.get("freeze") or _is_image(p, c):
                continue
            cur = float(c.get("speed", 1.0))
            action = op.get("action") or ("set" if op.get("value") else "inc")
            nv = _step(cur, action, op.get("value"), 1.25, 0.1, 8.0, 1.0, mult=True)
            if action == "off":
                nv = 1.0
            c["speed"] = round(nv, 3)
            if abs(nv - 1) > 1e-3 and not c.get("ramp"):
                c["ramp"] = 0.15
            n += 1
        if tg:
            out.changed.add(sq.sid)
    if not n:
        raise CommandError("Não achei o clipe para mudar a velocidade.")
    out.done.append(f"Velocidade ajustada em {n} clipe(s).")


def h_cut_range(p, op, ctx, out):
    for sq in seqs_for(p, op, ctx):
        L = seq_len(sq.clips)
        a = op.get("value")
        b = op.get("value2")
        if op.get("where") == "start" and a is not None and b is None:
            a, b = 0.0, a
        elif op.get("where") == "end" and a is not None and b is None:
            a, b = L - a, L
        if a is None:
            raise CommandError("Diga o trecho, por exemplo: “corta de 1:20 até 1:35” ou “tira os primeiros 5 segundos”.")
        if b is None:
            b = L
        a, b = max(0.0, min(a, b)), min(L, max(a, b))
        if b - a < 0.05:
            raise CommandError(f"O trecho {fmt_time(a)}–{fmt_time(b)} está fora do {sq.name} ({fmt_time(L)}).")
        if b - a >= L - 0.5:
            raise CommandError("Isso apagaria o vídeo inteiro.")
        sq.clips = cut_range(sq.clips, a, b)
        ripple(sq.owner, a, b)
        out.changed.add(sq.sid)
        out.done.append(f"{_cap(sq.name)}: apaguei {fmt_time(a)}–{fmt_time(b)} ({fmt_num(b - a, 1)} s). "
                        f"Agora tem {fmt_time(seq_len(sq.clips))}.")


def h_split(p, op, ctx, out):
    sq = seqs_for(p, op, ctx)[0]
    t = op.get("value") if op.get("value") is not None else (ctx.t if sq.sid == ctx.target else 0)
    loc = locate(sq.clips, t)
    if not loc or not _split(sq.clips, loc[0], loc[1]):
        raise CommandError("Ponha o cursor dentro de um clipe (longe das pontas) para dividir.")
    out.changed.add(sq.sid)
    out.done.append(f"Clipe dividido em {fmt_time(t)}.")


def h_delete_clip(p, op, ctx, out):
    for sq in seqs_for(p, op, ctx):
        tg = targets(p, sq, op, ctx, default="cursor")
        if not tg:
            raise CommandError("Não achei o clipe para apagar.")
        idx = sorted({i for i, _ in tg}, reverse=True)
        if len(idx) >= len([c for c in sq.clips if c.get("enabled", True)]):
            raise CommandError("Isso apagaria todos os clipes.")
        for i in idx:
            del sq.clips[i]
        out.changed.add(sq.sid)
        out.done.append(f"{_cap(sq.name)}: {len(idx)} clipe(s) apagado(s).")


def h_mute_clip(p, op, ctx, out):
    n = 0
    for sq in seqs_for(p, op, ctx):
        for i, _t in targets(p, sq, op, ctx, default="cursor"):
            if op.get("action") == "off":
                sq.clips[i].pop("mute", None)
            else:
                sq.clips[i]["mute"] = True
            n += 1
        out.changed.add(sq.sid)
    if not n:
        raise CommandError("Não achei o clipe.")
    out.done.append(f"Som {'de volta' if op.get('action') == 'off' else 'tirado'} em {n} clipe(s).")


def h_clip_volume(p, op, ctx, out):
    n = 0
    for sq in seqs_for(p, op, ctx):
        for i, _t in targets(p, sq, op, ctx, default="cursor"):
            c = sq.clips[i]
            cur = float(c.get("volume", 1.0))
            v = op.get("value")
            if v is not None and v > 2:
                v = v / 100
            nv = _step(cur, op.get("action") or ("set" if v is not None else "inc"), v, 1.25, 0.0, 2.0, 1.0, mult=True)
            c["volume"] = round(nv, 3)
            c.pop("mute", None)
            n += 1
        out.changed.add(sq.sid)
    if not n:
        raise CommandError("Não achei o clipe.")
    out.done.append(f"Volume ajustado em {n} clipe(s).")


def _out_time(clips: list[dict], i: int, t: float | None) -> float:
    """Instante no vídeo editado de (clipe, instante da origem)."""
    for c, o0, _o1 in sequence(clips):
        if c is clips[i]:
            u = src_to_out_in_clip(c, t) if t is not None else None
            return o0 + (u or 0.0)
    return 0.0


def _text_time(p: dict, sq: Seq, op: dict, ctx: Ctx, dur: float) -> float:
    L = seq_len(sq.clips)
    where = op.get("where") or ("time" if op.get("value2") is not None else "cursor")
    if where == "start":
        return 0.0
    if where == "end":
        return max(0.0, L - dur - 0.3)
    if where == "time":
        return min(max(0.0, float(op.get("value2") or 0)), max(0.0, L - 0.5))
    if where in ("best", "kills"):
        tg = targets(p, sq, op, ctx)
        if tg:
            return max(0.0, _out_time(sq.clips, *tg[0]) - 0.3)
    return min(max(0.0, ctx.t if sq.sid == ctx.target else 0.0), max(0.0, L - 0.5))


def h_text_add(p, op, ctx, out):
    key = op.get("param") if op.get("param") in TEXT_PRESETS else None
    text = op.get("text")
    if key is None:
        key = "cta" if op.get("where") == "end" and not text else "title" if op.get("where") == "start" else "hype"
    pr = TEXT_PRESETS[key]
    text = (text or pr["text"]).strip()[:200]
    dur = round(min(10.0, max(0.5, op.get("value") or (3.0 if key == "cta" else 2.5))), 2)
    for sq in seqs_for(p, op, ctx):
        L = seq_len(sq.clips)
        st = _text_time(p, sq, op, ctx, dur)
        en = min(L, st + dur)
        vert = sq.short is not None
        t = {"id": _id(), "text": text, "start": round(st, 2), "end": round(max(en, st + 0.5), 2), "x": 0.5,
             "y": pr["y"][1 if vert else 0], "size": pr["size"], "color": pr["color"],
             "box_color": pr.get("box_color", "#000000"), "style": pr["style"], "anim": pr["anim"]}
        sq.owner.setdefault("texts", []).append(t)
        out.done.append(f"{_cap(sq.name)}: texto “{text}” em {fmt_time(st)} por {fmt_num(dur, 1)} s.")


def h_text_remove(p, op, ctx, out):
    n = 0
    want = (op.get("text") or "").lower()
    for sq in seqs_for(p, op, ctx):
        old = sq.owner.get("texts") or []
        keep = [t for t in old if want and want not in t.get("text", "").lower()]
        n += len(old) - len(keep)
        sq.owner["texts"] = keep
    out.done.append(f"{n} texto(s) apagado(s).")


def h_hook(p, op, ctx, out):
    seqs = short_seqs(p, op, ctx)
    if not seqs:
        raise CommandError("O gancho é dos cortes verticais, e não há nenhum.")
    for sq in seqs:
        if op.get("action") == "off":
            sq.short["hook_text"] = ""
        else:
            if not op.get("text"):
                raise CommandError("Diga a frase, por exemplo: gancho “ACE NO PISTOL”.")
            sq.short["hook_text"] = op["text"][:120]
            if op.get("value"):
                sq.short["hook_seconds"] = round(min(10.0, max(0.5, op["value"])), 2)
    what = "tirado" if op.get("action") == "off" else "“" + str(op.get("text")) + "”"
    out.done.append(f"Gancho {what} em {len(seqs)} corte(s).")


def h_sfx_add(p, op, ctx, out):
    name = op.get("param") if op.get("param") in SFX_NAMES else "whoosh"
    vol = round(min(2.0, max(0.0, op.get("value") if op.get("value") is not None and op["value"] <= 2 else 1.0)), 2)
    n = 0
    for sq in seqs_for(p, op, ctx):
        times: list[float] = []
        where = op.get("where") or "cursor"
        if where == "all":          # nas transições: em cada corte entre clipes
            times = [o0 for _c, o0, _o1 in sequence(sq.clips)][1:]
        elif where == "time":
            times = [float(op.get("value2") or 0)]
        elif where == "start":
            times = [0.0]
        elif where == "end":
            times = [max(0.0, seq_len(sq.clips) - 1.0)]
        elif where in ("kills", "best"):
            times = [_out_time(sq.clips, i, t) for i, t in targets(p, sq, op, ctx)]
        else:
            times = [ctx.t if sq.sid == ctx.target else 0.0]
        marks = sq.owner.setdefault("sfx_marks", [])
        for t in times[:60]:
            marks.append({"id": _id(), "name": name, "t": round(max(0.0, t), 3), "volume": vol})
            n += 1
        marks.sort(key=lambda m: m["t"])
    if not n:
        raise CommandError("Não achei onde pôr o efeito.")
    out.done.append(f"Efeito “{SFX_NAMES[name]}” colocado em {n} ponto(s).")


def h_sfx_remove(p, op, ctx, out):
    n = 0
    for sq in seqs_for(p, op, ctx):
        old = sq.owner.get("sfx_marks") or []
        keep = [m for m in old if m.get("voice") or (op.get("param") in SFX_NAMES and m.get("name") != op["param"])]
        n += len(old) - len(keep)
        sq.owner["sfx_marks"] = keep
    out.done.append(f"{n} efeito(s) sonoro(s) apagado(s).")


def h_captions(p, op, ctx, out):
    lang = (op.get("text") or "pt").lower()[:5]
    lang = {"pt-br": "pt", "ptbr": "pt", "br": "pt"}.get(lang, lang)
    if lang not in ("pt", "en", "es"):
        lang = "pt"
    scope = op.get("scope") or "all"
    seqs = seqs_for(p, {**op, "scope": scope}, ctx)
    if op.get("action") == "off":
        for sq in seqs:
            if sq.short is not None:
                sq.short["captions_enabled"] = False
            else:
                p.setdefault("export", {})["burn_captions"] = False
        if scope == "all":
            p["captions_auto"] = {**(p.get("captions_auto") or {}), "enabled": False}
        out.done.append("Legendas desligadas" + (" nos cortes" if scope == "shorts" else "") + ".")
        return
    for sq in seqs:
        if sq.short is not None:
            sq.short["captions_enabled"] = True
            sq.short.pop("captions_edited", None)
        else:
            p.pop("subtitles_edited", None)
    p["captions_auto"] = {"enabled": True, "language": lang}
    tg = [sq.sid for sq in seqs]
    out.jobs.append({"kind": "captions", "targets": tg, "language": lang})
    names = {"pt": "português (Brasil)", "en": "inglês", "es": "espanhol"}
    out.done.append(f"Gerando legendas em {names[lang]} ({len(tg)} vídeo(s)); elas acompanham as próximas edições.")


def h_burn_captions(p, op, ctx, out):
    on = op.get("action") != "off"
    p.setdefault("export", {})["burn_captions"] = on
    if on and not p.get("subtitles"):
        out.jobs.append({"kind": "captions", "targets": ["main"],
                         "language": (p.get("captions_auto") or {}).get("language", "pt")})
        out.done.append("Legenda gravada no vídeo principal (gerando as legendas agora).")
    else:
        out.done.append("Legenda gravada no vídeo principal." if on else
                        "Legenda do vídeo principal só no arquivo .srt (não gravada na imagem).")


def h_layout(p, op, ctx, out):
    lay = op.get("param")
    if lay not in LAYOUTS:
        raise CommandError("Enquadramento desconhecido: recorte, fundo desfocado ou facecam em cima.")
    seqs = short_seqs(p, op, ctx)
    if not seqs:
        raise CommandError("Não há cortes verticais.")
    for sq in seqs:
        sq.short["layout"] = lay
    extra = " Marque onde está a sua câmera no corte (aba Cortes)." if lay == "split" else ""
    which = seqs[0].name if len(seqs) == 1 else f"{len(seqs)} cortes verticais"
    out.done.append(f"Enquadramento {LAYOUTS[lay]}: {which}.{extra}")


def h_export_settings(p, op, ctx, out):
    e = p.setdefault("export", {})
    param = op.get("param")
    if param == "resolution":
        v = int(op.get("value") or 1080)
        v = min((720, 1080, 1440, 2160), key=lambda r: abs(r - v))
        e["resolution"] = str(v)
        out.done.append(f"Exportação em {v}p" + (" (4K)" if v == 2160 else "") + ".")
    elif param == "fps":
        v = int(op.get("value") or 60)
        v = min((24, 25, 30, 50, 60), key=lambda r: abs(r - v))
        e["fps"] = str(v)
        out.done.append(f"Exportação em {v} fps (só sobe se a gravação tiver esses quadros).")
    elif param == "quality":
        q = op.get("text") if op.get("text") in ("rapida", "alta", "maxima") else "alta"
        e["quality"] = q
        out.done.append(f"Qualidade da exportação: {q}.")
    else:
        raise CommandError("Diga a resolução (1080p), os fps (60 fps) ou a qualidade (alta/máxima).")


def h_end_screen(p, op, ctx, out):
    e = p.setdefault("export", {})
    if op.get("action") == "off":
        e["end_screen"] = 0.0
        out.done.append("Sem tela final.")
        return
    v = round(min(20.0, max(5.0, op.get("value") or 10.0)), 1)
    e["end_screen"] = v
    out.done.append(f"Tela final de {fmt_num(v, 1)} s no vídeo principal (para os elementos finais do YouTube).")


def h_shorts_regen(p, op, ctx, out):
    opts = p.get("options") or {}
    count = int(op.get("value") or opts.get("shorts_count", 3) or 3)
    if op.get("action") == "inc":
        count = int(opts.get("shorts_count", 3) or 3) + int(op.get("value") or 1)
    count = max(1, min(8, count))
    _reedit(p, ctx, p.get("mode", "free"), p.get("format"), float(p.get("target_duration") or 60), count,
            only_shorts=True)
    out.changed.update(s["id"] for s in p.get("shorts") or [])
    out.client.append("shorts")
    out.done.append(f"Cortes verticais refeitos: {len(p.get('shorts') or [])} no total ({count} por plataforma).")


def h_logo(p, op, ctx, out):
    lg = p.get("logo")
    if not lg or not lg.get("file"):
        raise CommandError("Envie o logo primeiro (aba Texto).")
    action = op.get("action")
    param = op.get("param")
    if action == "off" and not param:
        lg["enabled"] = False
        out.done.append("Logo escondido.")
        return
    lg["enabled"] = True
    if param == "pos" or op.get("text") in LOGO_POS:
        pos = op.get("text") if op.get("text") in LOGO_POS else "tr"
        lg["pos"] = pos
        out.done.append(f"Logo no {LOGO_POS[pos]}.")
    elif param == "opacity":
        cur = float(lg.get("opacity", 0.85))
        lg["opacity"] = round(_step(cur, action or "set", op.get("value"), 0.15, 0.05, 1.0, 0.85), 3)
        out.done.append(f"Opacidade do logo {round(cur * 100)}% → {round(lg['opacity'] * 100)}%.")
    else:
        cur = float(lg.get("size", 0.14))
        lg["size"] = round(_step(cur, action or "inc", op.get("value"), 1.25, 0.04, 0.5, 0.14, mult=True), 4)
        out.done.append(f"Tamanho do logo {round(cur * 100)}% → {round(lg['size'] * 100)}% da tela.")


def h_export(p, op, ctx, out):
    scope = op.get("scope") or "current"
    seqs = seqs_for(p, {**op, "scope": scope}, ctx)
    tg = [sq.sid for sq in seqs if sq.short is None or sq.short.get("enabled", True)]
    out.jobs.append({"kind": "render", "targets": tg})
    out.done.append(f"Exportando {len(tg)} vídeo(s): acompanhe na aba Exportar.")


def ripple_insert(owner: dict, at: float, d: float) -> None:
    """Textos e efeitos depois de `at` andam `d` segundos (o vídeo ficou mais longo ali)."""
    if d <= 0:
        return
    for key in ("texts", "overlays"):
        items = []
        for t in owner.get(key) or []:
            if t["start"] >= at:
                items.append({**t, "start": round(t["start"] + d, 3), "end": round(t["end"] + d, 3)})
            elif t["end"] > at:
                items.append({**t, "end": round(t["end"] + d, 3)})
            else:
                items.append(t)
        if key in owner:
            owner[key] = items
    if "sfx_marks" in owner:
        owner["sfx_marks"] = [{**m, "t": round(m["t"] + d, 3)} if m["t"] >= at else m for m in owner["sfx_marks"]]


def _anchors(p: dict, c: dict) -> list[float]:
    """Instantes que precisam aparecer no clipe: abates, o lance marcado e as marcações."""
    ts = [float(k["t"]) for k in p.get("kills") or [] if c["start"] <= float(k["t"]) <= c["end"]]
    if c.get("fx_t") is not None:
        ts.append(float(c["fx_t"]))
    ts += [float(m) for m in p.get("markers") or [] if isinstance(m, (int, float)) and c["start"] <= m <= c["end"]]
    return sorted(ts)


def _region(items: list, region: str) -> list:
    if not items:
        return []
    L = items[-1][2]
    lo, hi = {"start": (0.0, L / 3), "middle": (L / 3, 2 * L / 3), "end": (2 * L / 3, L + 1)}.get(region, (0.0, L + 1))
    got = [it for it in items if lo <= (it[1] + it[2]) / 2 < hi]
    if not got and region == "start":
        got = items[:1]
    return got


def h_tighten(p, op, ctx, out):
    region = op.get("param") if op.get("param") in PACE_REGIONS else "all"
    loosen = op.get("action") in ("dec", "off")
    k = _num(op.get("value"), 0.25, 3.0, 1.0)
    pre, post = PACE_KEEP.get(p.get("mode", "free"), PACE_KEEP["free"])
    src_dur = float(p["source"]["duration"])
    where = PACE_REGIONS[region]
    for sq in seqs_for(p, op, ctx):
        _need_ready_clips(sq)
        before = seq_len(sq.clips)
        chosen = [it for it in _region(sequence(sq.clips), region) if is_source(it[0])]
        n = 0
        if loosen:
            # dá mais respiro: começa um pouco antes e termina um pouco depois, sem repetir imagem do vizinho
            live = [c for c in sq.clips if c.get("enabled", True) and is_source(c)]
            for c, o0, _o1 in reversed(chosen):
                i = next(j for j, x in enumerate(live) if x is c)
                prev_end = live[i - 1]["end"] if i > 0 and live[i - 1]["end"] <= c["start"] else 0.0
                nxt_start = live[i + 1]["start"] if i + 1 < len(live) and live[i + 1]["start"] >= c["end"] else src_dur
                a = max(prev_end, 0.0, c["start"] - 0.6 * k)
                b = min(nxt_start, src_dur, c["end"] + 0.5 * k)
                L0 = clip_out_length(c)
                old_start = c["start"]
                c["start"], c["end"] = round(a, 3), round(b, 3)
                L1 = clip_out_length(c)
                if L1 - L0 < 0.05:
                    continue
                head = src_to_out_in_clip(c, old_start) or 0.0
                ripple_insert(sq.owner, o0 + L0, max(0.0, L1 - L0 - head))
                ripple_insert(sq.owner, o0, head)
                n += 1
        else:
            frac = min(1.0, 0.5 * k)          # 1: metade da sobra; 2: toda a sobra
            for c, o0, o1 in reversed(chosen):
                anc = _anchors(p, c)
                s0, e0 = float(c["start"]), float(c["end"])
                if anc:
                    keep_a = max(s0, anc[0] - pre)
                    keep_b = min(e0, anc[-1] + post)
                    na = s0 + (keep_a - s0) * frac
                    nb = e0 - (e0 - keep_b) * frac
                else:                          # sem lance conhecido: tira das duas pontas
                    trim = (e0 - s0) * 0.15 * k
                    na, nb = s0 + trim, e0 - trim
                min_len = min(e0 - s0, 2.0 if not anc else 1.2)
                if nb - na < min_len:
                    mid = (na + nb) / 2
                    na, nb = max(s0, mid - min_len / 2), min(e0, mid + min_len / 2)
                oa = src_to_out_in_clip(c, na) or 0.0
                ob = src_to_out_in_clip(c, nb)
                ob = (o1 - o0) if ob is None else ob
                head, tail = oa, (o1 - o0) - ob
                if head < 0.25 and tail < 0.25:
                    continue
                if tail >= 0.25:
                    c["end"] = round(nb, 3)
                    ripple(sq.owner, o0 + ob, o1)
                if head >= 0.25:
                    c["start"] = round(na, 3)
                    ripple(sq.owner, o0, o0 + oa)
                n += 1
        after = seq_len(sq.clips)
        if not n or abs(after - before) < 0.2:
            if loosen:
                out.done.append(f"{_cap(sq.name)}: não há mais imagem livre em volta dos clipes {where}".rstrip()
                                + " para dar respiro; tente “deixa mais longo”.")
            else:
                out.done.append(f"{_cap(sq.name)}: {where + ' ' if where else ''}os clipes já começam e terminam perto "
                                "do lance; para cortar mais, tente “mais curto”.")
            continue
        out.changed.add(sq.sid)
        diff = abs(after - before)
        if loosen:
            out.done.append(f"{_cap(sq.name)}: mais respiro em {n} clipe(s){' ' + where if where else ''} "
                            f"(+{fmt_num(diff, 1)} s). Agora tem {fmt_time(after)}.")
        else:
            out.done.append(f"{_cap(sq.name)}: tirei {fmt_num(diff, 1)} s de partes paradas{' ' + where if where else ''}"
                            f" ({n} clipe(s)). Agora tem {fmt_time(after)}.")
        if sq.short is not None:
            lo_r, _hi, _ideal = short_rule(get_profile(p.get("mode", "free")), sq.short.get("platform", "tiktok"))
            if after < lo_r - 0.5:
                out.done.append(f"Atenção: ficou abaixo dos {fmt_num(lo_r, 0)} s que funcionam nessa plataforma.")


def h_style(p, op, ctx, out):
    key = op.get("param")
    if key not in STYLES:
        raise CommandError("Estilos: trailer, dinâmico, limpo, profissional, retrô, sombrio, engraçado, viral.")
    label, ops = STYLES[key]
    keep = {k: op[k] for k in ("scope", "platform") if op.get(k)}
    sub = apply_ops(p, [{**o, **keep} if o["op"] not in ("color", "color_preset", "audio", "end_fade") else dict(o)
                        for o in ops], ctx)
    out.done.append(f"Estilo {label}: " + (" ".join(sub.done) if sub.done else "nada a mudar."))
    out.failed += sub.failed
    out.jobs += sub.jobs
    out.client += sub.client
    out.changed |= sub.changed


_HANDLERS: dict[str, Callable] = {
    "undo": h_undo, "redo": h_redo, "duration": h_duration, "mode": h_mode, "color": h_color,
    "color_preset": h_color_preset, "audio": h_audio, "beatsync": h_beatsync, "transition": h_transition,
    "end_fade": h_end_fade, "slowmo": h_slowmo, "slowmo_off": h_slowmo_off, "freeze": h_freeze,
    "freeze_off": h_freeze_off, "zoom": h_zoom, "speed": h_speed, "cut_range": h_cut_range, "split": h_split,
    "delete_clip": h_delete_clip, "mute_clip": h_mute_clip, "clip_volume": h_clip_volume, "text_add": h_text_add,
    "text_remove": h_text_remove, "hook": h_hook, "sfx_add": h_sfx_add, "sfx_remove": h_sfx_remove,
    "captions": h_captions, "burn_captions": h_burn_captions, "layout": h_layout,
    "export_settings": h_export_settings, "end_screen": h_end_screen, "shorts_regen": h_shorts_regen,
    "logo": h_logo, "export": h_export, "tighten": h_tighten, "style": h_style, "joins": h_joins,
    "replay": h_replay, "clip_look": h_clip_look, "clip_fade": h_clip_fade, "trim": h_trim, "hide": h_hide,
    "save_version": h_save_version,
}
assert set(_HANDLERS) == set(OPS)


