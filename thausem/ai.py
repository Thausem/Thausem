"""Extra opcional e DESLIGADO por padrão: comandos livres com o Claude.

O editor não precisa disto: o entendedor local (command_parser.py) cobre os
comandos, as reclamações ("tá escuro"), os estilos e os erros de digitação sem
internet. Só com THAUSEM_AI=on, o pacote de requirements-ai.txt instalado e uma
credencial da Anthropic, o que o entendedor local não entender vai, com um
resumo do projeto (duração, clipes, abates, cor, áudio; nunca o vídeo), para o
Claude, que devolve as mesmas operações de commands.py.

Credenciais, em ordem: `ant auth login` (perfil salvo pelo CLI da Anthropic),
ANTHROPIC_API_KEY ou ANTHROPIC_AUTH_TOKEN.
"""

from __future__ import annotations

import json
import logging
import os
import pathlib
import sys
import threading
import time
from typing import Any

from . import commands as C

log = logging.getLogger("thausem.ai")

MODEL = os.environ.get("THAUSEM_AI_MODEL", "claude-opus-5-5")
EFFORT = os.environ.get("THAUSEM_AI_EFFORT", "low")
TIMEOUT = float(os.environ.get("THAUSEM_AI_TIMEOUT", "90"))
RETRY_AFTER = 600.0          # depois de erro de credencial/conexão, tenta de novo em 10 min

_lock = threading.Lock()
_client = None
_down_until = 0.0
_last_error = ""


class AIUnavailable(Exception):
    pass


def _sdk():
    try:
        import anthropic
    except ImportError:
        return None
    return anthropic


def _config_dir() -> pathlib.Path:
    env = os.environ.get("ANTHROPIC_CONFIG_DIR")
    if env:
        return pathlib.Path(env)
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        return (pathlib.Path(base) if base else pathlib.Path.home() / "AppData" / "Roaming") / "Anthropic"
    return pathlib.Path.home() / ".config" / "anthropic"


def _has_credentials() -> bool:
    if any(os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE")):
        return True
    d = _config_dir()
    try:
        return d.is_dir() and any(d.iterdir())
    except OSError:
        return False


def enabled() -> bool:
    return os.environ.get("THAUSEM_AI", "off").strip().lower() in ("on", "1", "true", "yes", "sim", "auto")


def status() -> dict:
    """Para /api/info: se o modo IA pode ser usado e por quê não."""
    if not enabled():
        return {"available": False, "reason": "desligada (padrão; THAUSEM_AI=on liga)"}
    if _sdk() is None:
        return {"available": False, "reason": "biblioteca anthropic não instalada (pip install -r requirements-ai.txt)"}
    if not _has_credentials():
        return {"available": False, "reason": "sem credenciais: rode `ant auth login` ou defina ANTHROPIC_API_KEY"}
    if time.time() < _down_until:
        return {"available": False, "reason": _last_error or "indisponível agora"}
    return {"available": True, "reason": "", "model": MODEL}


def available() -> bool:
    return status()["available"]


def _get_client():
    global _client
    with _lock:
        if _client is None:
            anthropic = _sdk()
            if anthropic is None:
                raise AIUnavailable("biblioteca anthropic não instalada")
            _client = anthropic.Anthropic(timeout=TIMEOUT, max_retries=2)
        return _client


def _mark_down(msg: str) -> None:
    global _down_until, _last_error
    _down_until = time.time() + RETRY_AFTER
    _last_error = msg


# ---------------------------------------------------------------------------
# Prompt e formato da resposta
# ---------------------------------------------------------------------------

def _enum_or_null(values) -> dict:
    return {"anyOf": [{"type": "string", "enum": list(values)}, {"type": "null"}]}


def _num_or_null(kind: str = "number") -> dict:
    return {"anyOf": [{"type": kind}, {"type": "null"}]}


OP_SCHEMA = {
    "type": "object",
    "properties": {
        "op": {"type": "string", "enum": list(C.OPS)},
        "scope": _enum_or_null(C.SCOPES),
        "platform": _enum_or_null(C.SHORT_PLATFORMS),
        "where": _enum_or_null(C.WHERES),
        "param": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "action": _enum_or_null(C.ACTIONS),
        "value": _num_or_null(),
        "value2": _num_or_null(),
        "index": _num_or_null("integer"),
        "text": {"anyOf": [{"type": "string"}, {"type": "null"}]},
    },
    "required": ["op", "scope", "platform", "where", "param", "action", "value", "value2", "index", "text"],
    "additionalProperties": False,
}

RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "ops": {"type": "array", "items": OP_SCHEMA},
    },
    "required": ["reply", "ops"],
    "additionalProperties": False,
}


def _vocab() -> str:
    lines = [f"- {k}: {v}" for k, v in C.OPS.items()]
    color = ", ".join(f"{k} ({v[3]})" for k, v in C.COLOR_PARAMS.items())
    audio = ", ".join(f"{k} ({v[4]})" for k, v in C.AUDIO_PARAMS.items())
    presets = ", ".join(f"{k} ({v})" for k, v in C.COLOR_PRESETS.items())
    texts = ", ".join(f"{k} ({v['label']})" for k, v in C.TEXT_PRESETS.items())
    return "\n".join(lines) + f"""

Parâmetros de cor: {color}.
Predefinições de cor: {presets}.
Parâmetros de áudio: {audio}.
Modelos de texto: {texts}.
Efeitos sonoros: {", ".join(C.SFX_NAMES)}. Transições: {", ".join(C.TRANSITIONS)}.
Layouts verticais: {", ".join(C.LAYOUTS)}. Posições do logo: {", ".join(C.LOGO_POS)}."""


SYSTEM = f"""Você é o assistente de edição do Thausem Editor, um editor de vídeo para gameplay de League of Legends e Counter-Strike 2 que gera um vídeo principal (YouTube) e cortes verticais (TikTok, Reels, Shorts).

O usuário escreve um pedido em português (às vezes informal, com gírias de jogo). Converta o pedido em operações de edição. Responda só com o JSON pedido:
- reply: uma frase curta em português do Brasil dizendo o que você vai fazer, ou perguntando o que falta quando o pedido não dá para entender. Não diga que já fez; o editor confirma depois.
- ops: a lista de operações, na ordem em que devem ser aplicadas. Use somente as operações abaixo. Deixe nulo todo campo que o pedido não define; o editor usa um padrão sensato.

Campos de cada operação:
- scope: current (o vídeo aberto no editor; padrão), main (vídeo principal), shorts (todos os cortes verticais), all (tudo).
- platform: tiktok | reels | shorts | tiktok60, para mexer só nos cortes dessa rede.
- where: cursor (no ponto do cursor), selected (clipe selecionado), kills (nos abates do jogador), best (nos melhores lances; index = quantos), all, start, end, time (no instante value), index (no clipe número index; 1 = primeiro, -1 = último).
- action: inc (aumentar), dec (diminuir), set (definir para value), on (ligar), off (desligar/tirar).
- value / value2: números. Tempos sempre em segundos do vídeo editado (1:20 = 80). Volumes e intensidades: 1 = normal.
- text: texto livre (o que escrever na tela, idioma das legendas pt|en|es, formato de exportação).

Operações:
{_vocab()}

Regras:
- "mais"/"menos" sem número: action inc/dec com value nulo (o editor usa um passo pequeno). Com número, use set com value.
- "deixa com X segundos/minutos": duration set com value em segundos. "mais curto": duration dec.
- Pedidos vagos de estilo viram a operação style (param trailer|dynamic|calm|pro|retro|dark|funny|viral): "mais cinematográfico" = style trailer; "mais dinâmico" = style dynamic; "som mais limpo" = audio voice_enhance inc + audio compressor inc.
- Ritmo: "o meio tá arrastado" = tighten param middle; "tira as partes paradas" = tighten param all value 2; "tá muito corrido" = tighten action dec.
- Reclamações pedem o contrário do problema: "tá escuro" = color brightness inc; "a voz tá baixa" = audio voice_volume inc; "a música tá alta" = audio music_volume dec.
- Para o vídeo principal ficar no padrão do YouTube use scope main; para "os cortes", "os verticais", "o tiktok" etc., use scope shorts e platform quando a rede for citada.
- Legendas em português: op captions com text "pt". "Grava a legenda no vídeo" = burn_captions on.
- Não invente operações para o que o editor não faz (por exemplo, trocar o jogo do vídeo, baixar música, publicar nas redes). Nesse caso explique em reply e devolva ops vazia.
- Se o pedido não for sobre editar este vídeo, explique em reply que você só edita o vídeo e devolva ops vazia.

Exemplos:
"deixa o vídeo com 8 minutos e mais contraste" -> duration set value 480; color param contrast action inc.
"câmera lenta nas 3 melhores jogadas" -> slowmo where best index 3.
"tira os primeiros 10 segundos" -> cut_range value 0 value2 10.
"coloca QUE ISSO no meio da tela no 0:45" -> text_add param hype text "QUE ISSO" value2 45.
"música mais baixa no tiktok" -> audio param music_volume action dec scope shorts platform tiktok.
"legenda em português em tudo" -> captions text "pt" scope all."""


def _round(x: Any, nd: int = 2):
    return round(float(x), nd) if isinstance(x, (int, float)) else x


def context(p: dict, ctx: C.Ctx) -> dict:
    """Resumo do projeto para a IA: o necessário para resolver "o segundo clipe", "no abate", etc."""
    from .retime import sequence, timeline_length

    def seq_info(sq: C.Seq, detail: bool) -> dict:
        info: dict = {"id": sq.sid, "name": sq.name, "length_s": _round(timeline_length(sq.clips), 1)}
        if sq.short is not None:
            info.update(platform=sq.short.get("platform"), layout=sq.short.get("layout"),
                        hook=sq.short.get("hook_text") or "", captions=bool(sq.short.get("captions_enabled")))
        if detail:
            clips = []
            for i, (c, o0, o1) in enumerate(sequence(sq.clips), 1):
                clips.append({"n": i, "out_start": _round(o0, 1), "out_end": _round(o1, 1),
                              "label": c.get("label") or "", "kills": c.get("kills") or 0,
                              "speed": _round(c.get("speed", 1.0)), "zoom": _round(c.get("zoom", 1.0)),
                              "freeze": bool(c.get("freeze")), "muted": bool(c.get("mute")),
                              "transition": c.get("transition") or "cut",
                              "selected": c.get("id") == ctx.sel})
            info["clips"] = clips
            owner = p if sq.short is None else sq.short
            info["texts"] = [{"text": t.get("text", ""), "at": _round(t.get("start", 0), 1)}
                             for t in owner.get("texts") or []][:20]
        return info

    cur = C._seq(p, ctx.target) or C._seq(p, "main")
    seqs = [C._seq(p, "main")] + [C.Seq(s["id"], s, "clips", s) for s in p.get("shorts") or []]
    color = {k: _round(v) for k, v in (p.get("color") or {}).items() if isinstance(v, (int, float))}
    audio = {k: _round(v) for k, v in (p.get("audio") or {}).items() if isinstance(v, (int, float, bool))}
    return {
        "mode": p.get("mode"),
        "format": p.get("format"),
        "source_length_s": _round((p.get("source") or {}).get("duration", 0), 1),
        "target_duration_s": p.get("target_duration"),
        "open_sequence": cur.sid,
        "cursor_s": _round(ctx.t, 1),
        "sequences": [seq_info(sq, sq.sid == cur.sid) for sq in seqs],
        "color": color,
        "audio": audio,
        "captions_main": bool(p.get("subtitles")),
        "logo": bool((p.get("logo") or {}).get("file")),
    }


def interpret(text: str, p: dict, ctx: C.Ctx, local_hint: dict | None = None) -> tuple[str, list[dict]]:
    """Devolve (resposta, operações). Levanta AIUnavailable se não der para usar a IA agora."""
    st = status()
    if not st["available"]:
        raise AIUnavailable(st["reason"])
    anthropic = _sdk()
    client = _get_client()
    payload = {"project": context(p, ctx), "command": text}
    if local_hint:
        payload["local_parser"] = local_hint
    try:
        resp = client.beta.messages.create(
            model=MODEL,
            max_tokens=4000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
            output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": RESPONSE_SCHEMA}},
        )
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
        _mark_down("credencial da Anthropic recusada")
        raise AIUnavailable("credencial da Anthropic recusada") from exc
    except getattr(anthropic, "CredentialsError", anthropic.AuthenticationError) as exc:
        _mark_down("sem credenciais válidas da Anthropic")
        raise AIUnavailable("sem credenciais válidas da Anthropic") from exc
    except anthropic.APIConnectionError as exc:
        _mark_down("sem conexão com a Anthropic")
        raise AIUnavailable("sem conexão com a Anthropic") from exc
    except anthropic.APIStatusError as exc:
        log.warning("IA recusou o pedido: %s", exc)
        raise AIUnavailable(f"a IA não respondeu (erro {exc.status_code})") from exc
    if resp.stop_reason == "refusal":
        return "A IA não aceitou esse pedido. Tente descrever a edição de outro jeito.", []
    if resp.stop_reason == "max_tokens":
        raise AIUnavailable("a resposta da IA veio incompleta")
    raw = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), "")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise AIUnavailable("a IA respondeu num formato inesperado") from exc
    ops = []
    for o in data.get("ops") or []:
        if isinstance(o, dict):
            clean = C.clean_op({k: v for k, v in o.items() if v is not None})
            if clean:
                ops.append(clean)
    return str(data.get("reply") or "").strip()[:400], ops
