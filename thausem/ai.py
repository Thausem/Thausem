"""Comandos livres com o Claude.

O pedido escrito vai com um resumo do projeto (duração, clipes, abates, cor,
áudio e os últimos comandos; nunca o vídeo) e o Claude devolve as mesmas
operações de commands.py, que o editor confere antes de aplicar.

Modos (guardados no editor):
    auto    comando curto que o entendedor local entende por completo roda na
            hora, sem internet; o resto vai para o Claude (padrão)
    always  todo comando vai para o Claude
    local   nunca usa o Claude

Sem credencial, sem internet ou se o Claude não responder, vale o entendedor
local (command_parser.py): os comandos nunca param de funcionar.

Credenciais, em ordem: a chave salva pela tela do editor, ANTHROPIC_API_KEY ou
ANTHROPIC_AUTH_TOKEN, e o perfil do `ant auth login` (CLI da Anthropic).
THAUSEM_AI=off desliga de vez.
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

# O primeiro que a conta aceitar; THAUSEM_AI_MODEL escolhe um fixo.
MODELS = [os.environ["THAUSEM_AI_MODEL"]] if os.environ.get("THAUSEM_AI_MODEL") else ["claude-opus-5-6", "claude-opus-5-5"]
EFFORT = os.environ.get("THAUSEM_AI_EFFORT", "low")
TIMEOUT = float(os.environ.get("THAUSEM_AI_TIMEOUT", "90"))
RETRY_AFTER = 120.0          # depois de um erro de conexão, tenta de novo em 2 min
MODES = ("auto", "always", "local")

_lock = threading.Lock()
_client = None
_model_i = 0
_down_until = 0.0
_last_error = ""
_store: pathlib.Path | None = None      # claude.json na pasta de trabalho: modo e chave


class AIUnavailable(Exception):
    pass


class KeyRejected(ValueError):
    pass


def _sdk():
    try:
        import anthropic
    except ImportError:
        return None
    return anthropic


def configure(path: str | pathlib.Path | None) -> None:
    """Onde guardar o modo e a chave digitada na tela (chamado pelo servidor)."""
    global _store
    _store = pathlib.Path(path) if path else None
    _reset()


def _reset() -> None:
    global _client, _down_until, _last_error, _model_i
    with _lock:
        _client = None
        _down_until, _last_error, _model_i = 0.0, "", 0


def _settings() -> dict:
    try:
        d = json.loads(_store.read_text(encoding="utf-8")) if _store else {}
    except (OSError, ValueError):
        d = {}
    return d if isinstance(d, dict) else {}


def _save_settings(d: dict) -> None:
    if _store is None:
        raise KeyRejected("Este servidor não tem onde guardar a chave.")
    _store.parent.mkdir(parents=True, exist_ok=True)
    tmp = _store.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)      # só o dono do arquivo lê
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f)
    tmp.replace(_store)


def _config_dir() -> pathlib.Path:
    env = os.environ.get("ANTHROPIC_CONFIG_DIR")
    if env:
        return pathlib.Path(env)
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        return (pathlib.Path(base) if base else pathlib.Path.home() / "AppData" / "Roaming") / "Anthropic"
    return pathlib.Path.home() / ".config" / "anthropic"


def _source() -> str | None:
    """De onde vem a credencial: key (tela), env (variável) ou login (`ant auth login`)."""
    if _settings().get("api_key"):
        return "key"
    if any(os.environ.get(k) for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")):
        return "env"
    if os.environ.get("ANTHROPIC_PROFILE"):
        return "login"
    d = _config_dir()
    try:
        return "login" if d.is_dir() and any(d.iterdir()) else None
    except OSError:
        return None


def enabled() -> bool:
    return os.environ.get("THAUSEM_AI", "auto").strip().lower() not in ("off", "0", "false", "no", "nao", "não")


def mode() -> str:
    m = _settings().get("mode")
    return m if m in MODES else "auto"


def set_mode(m: str) -> None:
    if m not in MODES:
        raise KeyRejected("Modo desconhecido.")
    _save_settings({**_settings(), "mode": m})


def status() -> dict:
    """Para a tela: se o Claude pode ser usado, com qual credencial e por que não."""
    out: dict = {"available": False, "reason": "", "code": "", "mode": mode(), "source": None, "model": MODELS[_model_i]}
    if not enabled():
        return {**out, "code": "off", "reason": "desligado neste servidor (THAUSEM_AI=off)"}
    if _sdk() is None:
        return {**out, "code": "sdk", "reason": "falta a biblioteca anthropic (pip install -r requirements.txt)"}
    out["source"] = _source()
    if not out["source"]:
        return {**out, "code": "credentials", "reason": "ainda não conectado a uma conta da Anthropic"}
    if time.time() < _down_until:
        return {**out, "code": "error", "reason": _last_error or "indisponível agora"}
    return {**out, "available": True}


def available() -> bool:
    return status()["available"]


def _new_client(key: str | None = None):
    anthropic = _sdk()
    if anthropic is None:
        raise AIUnavailable("biblioteca anthropic não instalada")
    kw = {"api_key": key} if key else {}
    return anthropic.Anthropic(timeout=TIMEOUT, max_retries=2, **kw)


def _get_client():
    global _client
    with _lock:
        if _client is None:
            _client = _new_client(_settings().get("api_key"))
        return _client


def _mark_down(msg: str) -> None:
    global _down_until, _last_error
    _down_until = time.time() + RETRY_AFTER
    _last_error = msg


def _check(client) -> None:
    """Consulta de graça (dados do modelo) para saber se a credencial vale."""
    anthropic = _sdk()
    for m in MODELS:
        try:
            client.models.retrieve(m)
            return
        except anthropic.NotFoundError:
            continue                    # a conta ainda não tem este modelo: tenta o próximo
    raise KeyRejected("A chave funciona, mas a conta não tem acesso aos modelos do Claude que o editor usa.")


def set_key(key: str) -> None:
    """Confere a chave na Anthropic e guarda. Levanta KeyRejected com o motivo."""
    key = (key or "").strip()
    if not key.startswith("sk-ant-") or len(key) < 30 or any(ch.isspace() for ch in key):
        raise KeyRejected("Isso não parece uma chave da Anthropic (ela começa com sk-ant-).")
    anthropic = _sdk()
    if anthropic is None:
        raise KeyRejected("Falta a biblioteca anthropic (pip install -r requirements.txt).")
    try:
        _check(_new_client(key))
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
        raise KeyRejected("A Anthropic recusou essa chave. Confira se copiou inteira e se ela não foi apagada.") from exc
    except anthropic.APIConnectionError as exc:
        raise KeyRejected("Não consegui falar com a Anthropic para conferir a chave. Verifique a internet.") from exc
    except anthropic.APIStatusError as exc:
        raise KeyRejected(f"A Anthropic respondeu com erro {exc.status_code} ao conferir a chave.") from exc
    _save_settings({**_settings(), "api_key": key})
    _reset()


def forget_key() -> None:
    d = _settings()
    d.pop("api_key", None)
    _save_settings(d)
    _reset()


def wants(parsed, use: str | None = None) -> bool:
    """Este comando vai para o Claude? (`parsed` = resultado do entendedor local)"""
    m = use if use in MODES else "local" if use == "off" else mode()
    if m == "local" or not available():
        return False
    if parsed.ops and all(o["op"] in ("undo", "redo") for o in parsed.ops) and parsed.complete:
        return False
    if m == "always":
        return True
    # O entendedor local acha as palavras que conhece e pula o resto. Só fica com ele o pedido direto, em que
    # nada foi pulado; exceções ("menos no último") e frases longas também vão para o Claude.
    return not parsed.complete or bool(parsed.vague) or parsed.parts > 3 or parsed.words > 14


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
        "suggestions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["reply", "ops", "suggestions"],
    "additionalProperties": False,
}


def _vocab() -> str:
    lines = [f"- {k}: {v}" for k, v in C.OPS.items()]
    color = ", ".join(f"{k} ({v[3]})" for k, v in C.COLOR_PARAMS.items())
    audio = ", ".join(f"{k} ({v[4]})" for k, v in C.AUDIO_PARAMS.items())
    presets = ", ".join(f"{k} ({v})" for k, v in C.COLOR_PRESETS.items())
    texts = ", ".join(f"{k} ({v['label']})" for k, v in C.TEXT_PRESETS.items())
    trans = ", ".join(f"{k} ({v})" for k, v in C.TRANSITIONS.items())
    joins = "; ".join(f"{k}: {v.hint}" for k, v in C.JOIN_STYLES.items())
    return "\n".join(lines) + f"""

Parâmetros de cor: {color}.
Predefinições de cor: {presets}.
Parâmetros de áudio: {audio}.
Modelos de texto: {texts}.
Efeitos sonoros: {", ".join(C.SFX_NAMES)}. 
Transições: {trans}.
Estilos de emenda: {joins}
Áreas que dá para esconder: {", ".join(f"{k} ({v[0]})" for k, v in C.HIDE_AREAS.items())}.
Layouts verticais: {", ".join(C.LAYOUTS)}. Posições do logo: {", ".join(C.LOGO_POS)}."""


SYSTEM = f"""Você é o assistente de edição do Thausem Editor, um editor de vídeo para gameplay de League of Legends e Counter-Strike 2 que gera um vídeo principal (YouTube) e cortes verticais (TikTok, Reels, Shorts).

O usuário escreve um pedido em português (às vezes informal, com gírias de jogo). Converta o pedido em operações de edição. Responda só com o JSON pedido:
- reply: uma ou duas frases curtas em português do Brasil, em tom de conversa, dizendo o que você vai fazer, ou perguntando o que falta quando o pedido não dá para entender. Não diga que já fez; o editor confirma depois. Se a pessoa pedir opinião ou ajuda ("o que você melhoraria?"), responda em até quatro frases olhando o resumo do projeto, sem mudar nada, e use suggestions.
- suggestions: de zero a três comandos prontos, curtos, que a pessoa pode clicar em seguida (por exemplo "emendas mais suaves", "replay do melhor lance"). Vazio quando não ajuda.
- ops: a lista de operações, na ordem em que devem ser aplicadas. Use somente as operações abaixo. Deixe nulo todo campo que o pedido não define; o editor usa um padrão sensato.

O campo history traz os últimos comandos e respostas: use para entender "mais um pouco", "agora no outro", "não gostei, volta" (op undo). O campo local_parser é o que um entendedor simples achou; ele erra nuances, então confira pelo texto do pedido.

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
- Cortes bruscos, "falta suavidade", "emendas": op joins (param suave é o normal para vídeo longo; dinamico para montagem; cinema para trailer; seco para tirar). Uma transição específica: op transition com o nome da lista; where cursor/index para um corte só.
- Cor de um clipe só ("esse clipe tá escuro"): op clip_look. Cor do vídeo todo: op color.
- Esconder chat, nick, minimapa: op hide.
- Legendas em português: op captions com text "pt". "Grava a legenda no vídeo" = burn_captions on.
- Não invente operações para o que o editor não faz (por exemplo, trocar o jogo do vídeo, baixar música, publicar nas redes). Nesse caso explique em reply e devolva ops vazia.
- Se o pedido não for sobre editar este vídeo, explique em reply que você só edita o vídeo e devolva ops vazia.

Exemplos:
"deixa o vídeo com 8 minutos e mais contraste" -> duration set value 480; color param contrast action inc.
"câmera lenta nas 3 melhores jogadas" -> slowmo where best index 3.
"tira os primeiros 10 segundos" -> cut_range value 0 value2 10.
"coloca QUE ISSO no meio da tela no 0:45" -> text_add param hype text "QUE ISSO" value2 45.
"música mais baixa no tiktok" -> audio param music_volume action dec scope shorts platform tiktok.
"legenda em português em tudo" -> captions text "pt" scope all.
"os cortes estão secos demais, quero algo mais fluido" -> joins param suave.
"faz um replay do ace e esconde meu chat" -> replay where best; hide param chat text blur."""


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
                              "transition": c.get("transition") or "cut", "media": bool(c.get("media")),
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


def interpret(text: str, p: dict, ctx: C.Ctx, local_hint: dict | None = None,
              note: str = "") -> tuple[str, list[dict], list[str]]:
    """Devolve (resposta, operações, sugestões). Levanta AIUnavailable se não der para usar o Claude agora."""
    global _model_i
    st = status()
    if not st["available"]:
        raise AIUnavailable(st["reason"])
    anthropic = _sdk()
    client = _get_client()
    payload = {"project": context(p, ctx), "command": text}
    if local_hint:
        payload["local_parser"] = local_hint
    if note:
        payload["note"] = note
    if p.get("command_log"):
        payload["history"] = [{"command": h.get("text", ""), "reply": h.get("reply", "")[:300]} for h in p["command_log"][-5:]]
    content = json.dumps(payload, ensure_ascii=False)
    try:
        while True:
            try:
                resp = client.beta.messages.create(
                    model=MODELS[_model_i],
                    max_tokens=6000,
                    betas=["server-side-fallback-2026-07-01"],
                    fallbacks="default",
                    system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
                    messages=[{"role": "user", "content": content}],
                    output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": RESPONSE_SCHEMA}},
                )
                break
            except (anthropic.NotFoundError, anthropic.BadRequestError):
                if _model_i + 1 >= len(MODELS):
                    raise
                _model_i += 1           # a conta não tem este modelo: usa o próximo daqui em diante
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
        _mark_down("credencial da Anthropic recusada")
        raise AIUnavailable("credencial da Anthropic recusada") from exc
    except getattr(anthropic, "CredentialsError", anthropic.AuthenticationError) as exc:
        _mark_down("sem credenciais válidas da Anthropic")
        raise AIUnavailable("sem credenciais válidas da Anthropic") from exc
    except anthropic.APIConnectionError as exc:
        _mark_down("sem conexão com a Anthropic")
        raise AIUnavailable("sem conexão com a Anthropic") from exc
    except anthropic.RateLimitError as exc:
        raise AIUnavailable("limite de uso da conta da Anthropic atingido agora") from exc
    except anthropic.APIStatusError as exc:
        log.warning("O Claude recusou o pedido: %s", exc)
        if "credit balance" in str(exc).lower():
            _mark_down("a conta da Anthropic está sem créditos")
            raise AIUnavailable("a conta da Anthropic está sem créditos") from exc
        raise AIUnavailable(f"a Anthropic devolveu o erro {exc.status_code}") from exc
    if resp.stop_reason == "refusal":
        return "O Claude não aceitou esse pedido. Tente descrever a edição de outro jeito.", [], []
    if resp.stop_reason == "max_tokens":
        raise AIUnavailable("a resposta do Claude veio incompleta")
    raw = next((b.text for b in resp.content if getattr(b, "type", "") == "text"), "")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise AIUnavailable("o Claude respondeu num formato inesperado") from exc
    ops = []
    for o in data.get("ops") or []:
        if isinstance(o, dict):
            clean = C.clean_op({k: v for k, v in o.items() if v is not None})
            if clean:
                ops.append(clean)
    sug = [x.strip()[:80] for x in data.get("suggestions") or [] if isinstance(x, str) and x.strip()][:3]
    return str(data.get("reply") or "").strip()[:900], ops, sug
