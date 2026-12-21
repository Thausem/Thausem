"""Pedido inicial: o que a pessoa espera do vídeo, escrito antes da pré-edição.

    "vídeo de 8 minutos só com as teamfights, guarda o melhor pro final,
     legenda em português e 2 cortes por plataforma"

vira três coisas, sem internet:
    options  o que muda na pré-edição (duração, formato, cortes, legendas)
    prefs    como escolher os lances (ritmo, ordem, mínimo de abates, plataformas)
    ops      comandos comuns aplicados depois da pré-edição ("mais contraste")

`understood` explica em português o que foi entendido; `notes` diz com
honestidade o que o editor não detecta sozinho (Barão, clutch...).
"""

from __future__ import annotations

import re

from . import command_parser as CP
from .command_parser import NUM, Clause, has, num_value
from .profiles import PLATFORMS, PROFILES, get_profile

MAX_LEN = 1000
_PLAT = r"(?:tik ?tok|reels|instagram|youtube shorts|shorts)"
PLAT_LIST_RE = re.compile(rf"(?i)\b({_PLAT})\s*(?:,|\be\b)\s*(?={_PLAT}\b)")

KILL_LABEL = {
    "cs2": {2: "2K ou mais", 3: "3K ou mais", 4: "4K ou mais", 5: "ACE (5 abates)"},
    "lol": {2: "lutas com 2+ abates (teamfights)", 3: "lutas grandes (3+ abates)", 4: "quadrakills ou mais",
            5: "pentakills"},
    "free": {},
}
NOTE_MARK = "marque o momento com a tecla M na timeline e clique em “Refazer a pré-edição”."


def _b(param: str, value=None, text: str | None = None) -> dict:
    op: dict = {"op": "_brief", "param": param}
    if value is not None:
        op["value"] = value
    if text is not None:
        op["text"] = text
    return op


def _rules(mode: str) -> list:
    """Regras do pedido inicial, tentadas antes das regras dos comandos."""

    def r_order(c: Clause, ctx: dict):
        s = c.n
        if has(r"\b(ordem cronologica|na ordem (?:que|em que) (?:aconteceu|aconteceram|foi)|na ordem do jogo|"
               r"na ordem da partida|em ordem|na sequencia (?:do jogo|da partida)|seguindo a partida)\b", s):
            return [_b("order", text="chrono")]
        if has(r"\b(melhor (?:lance |jogada |parte |momento )?(?:para o|pro|no) final|guarda\w* (?:o|a) melhor|"
               r"termin\w* com (?:o|a) melhor|fech\w* com (?:o|a) melhor|crescend\w*|do pior (?:para o|pro) melhor|"
               r"(?:vai )?crescendo|deixa (?:o|a) melhor (?:para o|pro) (?:fim|final))\b", s):
            return [_b("order", text="crescendo")]
        return None

    def r_teaser(c: Clause, ctx: dict):
        s = c.n
        if has(r"\b(sem gancho|sem abertura|sem teaser|sem cold open|nao (?:quero|precisa) (?:de )?gancho)\b", s):
            return [_b("teaser", 0)]
        if has(r"\b(comec\w* com (?:o|a) melhor|abr\w* com (?:o|a) melhor|gancho no comeco|melhor (?:lance|jogada|"
               r"momento) no comeco|abertura com|teaser|cold open|prend\w* (?:a atencao )?(?:logo )?no comeco|"
               r"segur\w* (?:a pessoa|o publico) no comeco)\b", s):
            return [_b("teaser", 1)]
        return None

    def r_effects(c: Clause, ctx: dict):
        s = c.n
        if has(r"\bsem efeitos? sonoros?\b", s):
            return None
        if has(r"\b(sem efeitos?|sem camera lenta|sem slow|sem firula|sem frescura|sem zoom|sem enfeites?|"
               r"so os cortes|corte seco em tudo|sem exagero)\b", s):
            return [_b("effects", 0)]
        if has(r"\b(muitos efeitos|bastante efeito|cheio de efeitos?|com efeitos|com muito efeito|caprich\w* nos "
               r"efeitos)\b", s):
            return [_b("effects", 1)]
        return None

    def r_kills(c: Clause, ctx: dict):
        s = c.n
        n = None
        if mode == "lol":
            if has(r"\bpenta\w*\b", s):
                n = 5
            elif has(r"\bquadra\w*\b", s):
                n = 4
            elif has(r"\b(triple\w*|tripla\w*|lutas? grandes?|teamfights? grandes?|brigas? grandes?)\b", s):
                n = 3
            elif has(r"\b(teamfights?|team ?fights?|lutas?(?: em equipe| de time)?|brigas?|double\w*|duplas?|"
                     r"multi ?kills?)\b", s):
                n = 2
        elif mode == "cs2":
            if has(r"\b(aces?|5 ?ks?|cinco abates)\b", s):
                n = 5
            elif has(r"\b(4 ?ks?|quadra\w*|quatro abates)\b", s):
                n = 4
            elif has(r"\b(3 ?ks?|triple\w*|tres abates)\b", s):
                n = 3
            elif has(r"\b(2 ?ks?|double\w*|multi ?kills?|dois abates)\b", s):
                n = 2
        if n is None:
            return None
        return [_b("min_kills", n)]

    def r_undetected(c: Clause, ctx: dict):
        s = c.n
        if mode == "lol" and has(r"\b(barao|baron|dragao|dragoes|drake|dragon|arauto|herald|torres?|inibidor\w*|"
                                 r"nexus|objetivos?|elder|anciao)\b", s):
            return [_b("note", text="Barão, dragão, arauto e torres ainda não são detectados sozinhos: " + NOTE_MARK)]
        if mode == "lol" and has(r"\b(minhas mortes|mortes|morr\w*|tela cinza)\b", s):
            return [_b("note", text="As suas mortes não são detectadas; o editor já pula os trechos sem ação.")]
        if mode == "cs2" and has(r"\b(clutch\w*|1 ?v ?\d|1 ?x ?\d|headshots?|\bhs\b|one ?taps?|wallbang\w*|no ?scope\w*|"
                                 r"bomba|defus\w*|plant\w*|retake\w*)\b", s):
            return [_b("note", text="Clutch, headshot e bomba não são detectados (o editor lê os abates do kill feed, "
                                    "não o tipo): " + NOTE_MARK)]
        if has(r"\b(quando eu falo|minhas falas|partes? faladas?|quando falo|risadas?|momentos engracados|"
               r"reac(?:ao|oes))\b", s):
            return [_b("note", text="Falas, risadas e reações não são reconhecidas como lance; as mais altas costumam "
                                    "entrar pelos picos de som. Para garantir, " + NOTE_MARK)]
        return None

    def r_shorts(c: Clause, ctx: dict):
        s = c.n
        out = []
        if has(r"\b(sem cortes(?: verticais)?|sem shorts|sem videos curtos|nao (?:quero|precisa) (?:de )?(?:cortes|"
               r"shorts)|so o (?:video )?principal|so o video longo|nenhum corte)\b", s):
            return [_b("shorts_count", 0)]
        plats = []
        if has(r"\b(so|apenas|somente)\b", s) and has(r"\b(tik ?tok|reels|instagram|shorts|youtube shorts)\b", s) and \
                not has(r"\b(principal|video longo)\b", s):
            if has(r"\btik ?tok\b", s):
                plats.append("tiktok")
            if has(r"\b(reels|instagram)\b", s):
                plats.append("reels")
            if has(r"\b(shorts|youtube shorts)\b", s):
                plats.append("shorts")
            out.append(_b("platforms", text=",".join(plats)))
        if has(r"\b(monetiz\w*|recompensas?|creator rewards|tik ?tok de (?:1|um) min\w*|1 min\w* no tik ?tok)\b", s):
            out.append(_b("tiktok60", 1))
        m = re.search(rf"\b({NUM})\s+(?:cortes?|shorts|clipes? curtos|videos? curtos|verticais|tiktoks|reels)\b", s)
        if m and not has(r"\b(segundos?|seg|minutos?)\s*$", s[:m.start()]):
            k = num_value(m.group(1))
            if k is not None and 0 <= k <= 8:
                out.append(_b("shorts_count", int(k)))
                d = re.search(rf"\bde\s+({NUM})\s*(s|seg|segundos?)\b", s[m.end():])
                if d and num_value(d.group(1)):
                    out.append(_b("short_duration", num_value(d.group(1))))
        return out or None

    def r_size(c: Clause, ctx: dict):
        s = c.n
        if has(r"\b(resumo|montagem|frag ?movie|highlights)\b", s) or c.times:
            return None
        if has(r"\b(video|ele|edicao|um|uma|algo)\s+(?:bem\s+|mais\s+)?(curt[oa]|curtinh[oa]|rapid[oa]|enxut[oa]|"
               r"pequen[oa])\b", s):
            return [_b("size", 0.6)]
        if has(r"\b(video|ele|edicao|um|uma)\s+(?:bem\s+|mais\s+)?(long[oa]|complet[oa]|comprid[oa]|grande)\b", s):
            return [_b("size", 1.5)]
        return None

    def r_pace(c: Clause, ctx: dict):
        s = c.n
        if has(r"\b(direto ao ponto|sem enrolac\w*|sem enrolar|so a acao|so acao|sem tempo morto|sem partes paradas|"
               r"sem nada parado|ritmo rapido|rapid[oa] e dinamic[oa]|sem pausa|frenetic[oa])\b", s):
            return [_b("pace", 0.7)]
        if has(r"\b(mais contexto|mostra\w* (?:o )?contexto|com calma|sem pressa|mais respiro|deixa respirar|"
               r"ritmo (?:mais )?calmo|explicad[oa])\b", s):
            return [_b("pace", 1.4)]
        return None

    subs = [r_undetected, r_order, r_teaser, r_shorts, r_kills, r_effects, r_pace, r_size]

    def r_brief(c: Clause, ctx: dict):
        """Todas as regras do pedido na mesma parte ("vídeo curto das lutas grandes" = duas coisas)."""
        ops: list[dict] = []
        for f in subs:
            ops += f(c, ctx) or []
        if not ops:
            return None
        m = CP.r_mode(c, ctx)
        if m:
            ops += m
        elif c.times and not any(o.get("param") == "short_duration" for o in ops):
            if has(r"\b(cortes?|shorts|verticais|tik ?tok|reels|instagram)\b", c.n):
                ops.append(_b("short_duration", c.secs))
            elif has(r"\b(video|de|com|ter|tenha|minutos?)\b", c.n):
                ops.append({"op": "duration", "action": "set", "value": c.secs})
        return ops

    return [r_brief]


def _fmt_time(t: float) -> str:
    t = int(round(t))
    return f"{t // 60}:{t % 60:02d}" if t >= 60 else f"{t} s"


def parse_brief(text: str, mode: str = "free", options: dict | None = None) -> dict:
    """Entende o pedido inicial. `options` são as escolhas do formulário (modo, formato, duração...)."""
    text = (text or "").strip()[:MAX_LEN]
    base = dict(options or {})
    mode = mode if mode in PROFILES else "free"
    res: dict = {"text": text, "options": {}, "prefs": {}, "ops": [], "understood": [], "notes": [],
                 "unknown": [], "suggestions": [], "fixes": [], "vague": [], "hints": []}
    if not text:
        return res
    # "só para TikTok e Reels": a lista de plataformas fica numa parte só
    joined = PLAT_LIST_RE.sub(lambda m: m.group(1) + " + ", text)
    parsed = CP.parse(joined, {"mode": mode}, extra_rules=_rules(mode))
    o, pr, und = res["options"], res["prefs"], res["understood"]
    after: list[tuple[dict, str]] = []
    jobs_export = False
    dur_factor = 1.0
    for op, src in zip(parsed.ops, parsed.sources):
        kind = op["op"]
        if kind == "_brief":
            k, v, t = op["param"], op.get("value"), op.get("text")
            if k == "note":
                if t not in res["notes"]:
                    res["notes"].append(t)
            elif k == "order":
                pr["order"] = t
            elif k == "teaser":
                pr["teaser"] = bool(v)
            elif k == "effects":
                pr["effects"] = bool(v)
            elif k == "min_kills":                 # "aces e 4Ks" = a partir de 4
                pr["min_kills"] = min(int(v), pr.get("min_kills", 99))
            elif k == "pace":
                pr["pace"] = round(pr.get("pace", 1.0) * v, 3)
            elif k == "size":
                dur_factor *= v
            elif k == "shorts_count":
                o["shorts_count"] = int(v)
            elif k == "tiktok60":
                o["tiktok60"] = True
            elif k == "platforms":
                pr["platforms"] = sorted(set(pr.get("platforms", [])) | {x for x in (t or "").split(",") if x})
            elif k == "short_duration":
                o_short = float(v)
                res["short_duration"] = o_short
            continue
        if kind == "duration" and op.get("scope") in (None, "main", "current") and not op.get("platform"):
            if op.get("action") == "set" and op.get("value"):
                o["duration"] = float(op["value"])
            elif op.get("action") in ("inc", "dec"):
                dur_factor *= (1.25 if op["action"] == "inc" else 0.8) ** (op.get("value") or 1)
            continue
        if kind == "mode":
            if op.get("param") in PROFILES and op["param"] != mode:
                o["mode"] = op["param"]
            if op.get("text"):
                o["format"] = op["text"]
            if op.get("value"):
                o["duration"] = float(op["value"])
            continue
        if kind == "shorts_regen":
            if op.get("value") is not None:
                o["shorts_count"] = int(max(0, min(8, op["value"])))
            continue
        if kind == "captions":
            o["captions_auto"] = op.get("action") != "off"
            if op.get("text") and op.get("action") != "off":
                o["captions_language"] = op["text"]
            continue
        if kind == "tighten" and op.get("param") in (None, "all") and not op.get("scope"):
            k = op.get("value") or 1.0
            pr["pace"] = round(pr.get("pace", 1.0) * ((1.3 ** k) if op.get("action") in ("dec", "off") else
                                                     (0.75 ** k)), 3)
            continue
        if kind in ("undo", "redo"):
            continue
        if kind == "export":
            jobs_export = True
        after.append((op, src))

    # duração e formato finais (para mostrar e para a pré-edição)
    eff_mode = o.get("mode", mode)
    prof = get_profile(eff_mode)
    keys = {f.key for f in prof.formats}
    if o.get("format") and o["format"] not in keys:      # "montagem" no CS2 = frag movie, e vice-versa
        o["format"] = {"montage": "fragmovie", "fragmovie": "montage"}.get(o["format"], o["format"])
    fmt = prof.get_format(o.get("format") or (base.get("format") if eff_mode == mode else None))
    if o.get("format") and fmt.key != o["format"]:
        o.pop("format")                          # formato que não existe neste modo
    dur = float(o.get("duration") or base.get("duration") or fmt.ideal_s)
    if dur_factor != 1.0:
        dur = max(15.0, dur * dur_factor)
        o["duration"] = round(dur, 1)

    if "mode" in o:
        und.append(f"Modo: {prof.label}")
    if "format" in o:
        und.append(f"Formato: {fmt.label}")
    if "duration" in o:
        und.append(f"Vídeo principal com {_fmt_time(o['duration'])}")
    if pr.get("min_kills"):
        lab = KILL_LABEL.get(eff_mode, {}).get(pr["min_kills"], f"lances com {pr['min_kills']}+ abates")
        und.append(f"Só os lances: {lab}")
    if pr.get("order") == "chrono":
        und.append("Na ordem em que aconteceu")
    elif pr.get("order") == "crescendo":
        und.append("O melhor lance fica para o final")
    if pr.get("teaser") is True:
        und.append("Abre com o melhor lance (gancho)")
    elif pr.get("teaser") is False:
        und.append("Sem abertura com gancho")
    if pr.get("effects") is False:
        und.append("Sem câmera lenta e zoom automáticos")
    elif pr.get("effects") is True:
        und.append("Com câmera lenta e zoom nos melhores lances")
    if pr.get("pace"):
        if pr["pace"] < 0.97:
            und.append("Ritmo mais enxuto: menos tempo antes e depois de cada lance")
        elif pr["pace"] > 1.03:
            und.append("Mais contexto em volta de cada lance")
        else:
            pr.pop("pace")
    if "shorts_count" in o:
        und.append("Sem cortes verticais" if o["shorts_count"] == 0 else
                   f"{o['shorts_count']} corte(s) vertical(is) por plataforma")
    if pr.get("platforms"):
        names = [PLATFORMS.get(x, {}).get("label", x) for x in pr["platforms"]]
        und.append("Cortes só para " + " e ".join(names))
    if res.get("short_duration"):
        und.append(f"Cortes verticais com {_fmt_time(res['short_duration'])}")
        after.insert(0, ({"op": "duration", "action": "set", "value": res["short_duration"], "scope": "shorts"}, ""))
    if o.get("tiktok60"):
        und.append("Compilado de 1 min+ para o TikTok (monetizável)")
    if "captions_auto" in o:
        lang = {"pt": "português", "en": "inglês", "es": "espanhol"}.get(o.get("captions_language", "pt"), "português")
        und.append(f"Legendas automáticas em {lang}" if o["captions_auto"] else "Sem legendas automáticas")
    seen = []
    for _op, src in after:
        if src and src not in seen:
            seen.append(src.replace(" + ", " e "))
    if seen:
        und.append("Depois da pré-edição: " + ", ".join(f"“{x}”" for x in seen))
    if jobs_export:
        res["notes"].append("A exportação começa sozinha quando a pré-edição terminar.")
    res["ops"] = [op for op, _src in after]
    res["unknown"] = parsed.unknown
    res["vague"] = [v.replace(" + ", " e ") for v in parsed.vague]
    res["fixes"] = [list(f) for f in parsed.fixes]
    if parsed.unknown:
        res["suggestions"] = CP.suggest(" ".join(parsed.unknown))
    res["hints"] = parsed.hints
    return res


EXAMPLES = {
    "free": ["vídeo de 5 minutos com os melhores momentos", "tira as partes paradas", "legenda em português",
             "3 cortes por plataforma", "começa com o melhor momento", "sem firula"],
    "lol": ["vídeo de 8 minutos só com as teamfights", "guarda o melhor pro final", "legenda em português",
            "2 cortes por plataforma", "estilo trailer", "inclui o barão"],
    "cs2": ["frag movie de 2 minutos", "só os aces e 4Ks", "câmera lenta nos abates", "flash entre os cortes",
            "3 cortes de 30 segundos", "só para TikTok e Reels"],
}
