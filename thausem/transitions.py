"""Transições entre clipes e emendas suaves.

Toda transição acontece no começo do clipe que entra: a *continuação* do clipe
anterior (o que vem na gravação logo depois do corte) aparece por cima e some.
Por isso a duração do vídeo nunca muda, e as legendas, os textos e a música
continuam no lugar.

O som faz o mesmo em todo corte, inclusive no corte seco: o fim de um clipe se
mistura com o começo do outro (crossfade), que é o que mais tira a sensação de
corte brusco num vídeo longo.
"""

from __future__ import annotations

import functools
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class Transition:
    label: str          # nome no editor
    group: str          # basicas | movimento | formas | jogo
    dur: float          # duração sugerida (s)
    say: str            # nome nas respostas dos comandos
    hint: str = ""


TRANSITIONS: dict[str, Transition] = {
    "cut": Transition("Corte seco", "basicas", 0.0, "corte seco", "Troca direta. O som ainda se mistura."),
    "dissolve": Transition("Dissolver", "basicas", 0.5, "dissolver", "Uma cena some dentro da outra. A mais suave."),
    "black": Transition("Escurecer", "basicas", 0.4, "escurecer", "Passa pelo preto: troca de partida ou de assunto."),
    "flash": Transition("Flash branco", "basicas", 0.3, "flash branco", "Clarão rápido, bom para entrar no lance."),
    "blur": Transition("Desfocar", "basicas", 0.4, "desfoque", "A imagem borra e volta na cena seguinte."),
    "zoom": Transition("Zoom", "movimento", 0.35, "zoom de passagem", "A câmera entra numa cena e sai na outra."),
    "whip": Transition("Chicote", "movimento", 0.3, "chicote", "Virada rápida de câmera, com borrão de movimento."),
    "push_left": Transition("Empurrar ←", "movimento", 0.4, "empurrar para a esquerda"),
    "push_right": Transition("Empurrar →", "movimento", 0.4, "empurrar para a direita"),
    "push_up": Transition("Empurrar ↑", "movimento", 0.4, "empurrar para cima"),
    "push_down": Transition("Empurrar ↓", "movimento", 0.4, "empurrar para baixo"),
    "wipe_left": Transition("Cortina ←", "formas", 0.45, "cortina para a esquerda"),
    "wipe_right": Transition("Cortina →", "formas", 0.45, "cortina para a direita"),
    "circle": Transition("Círculo", "formas", 0.45, "círculo", "A cena seguinte abre do centro."),
    "clock": Transition("Relógio", "formas", 0.5, "relógio"),
    "diagonal": Transition("Diagonal", "formas", 0.45, "diagonal"),
    "slices": Transition("Persianas", "formas", 0.45, "persianas"),
    "glitch": Transition("Glitch", "jogo", 0.25, "glitch", "Interferência digital, estilo frag movie."),
    "pixel": Transition("Pixelado", "jogo", 0.4, "pixelado", "A imagem vira blocos e volta."),
}
GROUPS = {"basicas": "Básicas", "movimento": "Movimento", "formas": "Formas", "jogo": "Estilo game"}
TRANSITION_DEFAULT = {k: t.dur for k, t in TRANSITIONS.items() if k != "cut"}
DIPS = {"black", "flash"}                       # pintam uma cor por cima (uma imagem só)
DUAL = set(TRANSITION_DEFAULT) - DIPS           # misturam as duas imagens

_XFADE = {"dissolve": "fade", "blur": "hblur", "wipe_left": "smoothleft", "wipe_right": "smoothright",
          "circle": "circleopen", "clock": "radial", "diagonal": "diagtl", "slices": "hlslice", "pixel": "pixelize"}


@functools.lru_cache(maxsize=4)
def _xfade_names(ffmpeg: str) -> str:
    try:
        return subprocess.run([ffmpeg, "-hide_banner", "-h", "filter=xfade"], capture_output=True, text=True,
                              encoding="utf-8", errors="ignore", timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def _ease(p: str) -> str:
    return f"({p}*{p}*(3-2*{p}))"


def blend(g, ffmpeg: str, kind: str, a: str, b: str, W: int, H: int, nd: int, rate: str, fps: float) -> str:
    """Junta `a` (continuação do anterior) e `b` (começo do novo), os dois com `nd` quadros."""
    d = nd / fps
    p = f"min(1,n/{max(1, nd - 1)})"
    if kind in ("push_left", "push_right", "whip"):
        first, second = (a, b) if kind != "push_right" else (b, a)
        x = f"{W}*{_ease(p)}" if kind != "push_right" else f"{W}*(1-{_ease(p)})"
        f = ["hstack=inputs=2", f"crop=w={W}:h={H}:x='{x}':y=0"]
        if kind == "whip":     # borrão horizontal forte no meio do movimento, leve nas pontas
            for size, lo, hi in ((0.012, 0.0, 1.0), (0.03, 0.2, 0.8)):
                f.append(f"avgblur=sizeX={max(3, int(W * size))}:sizeY=1:"
                         f"enable='between(t,{d * lo:.4f},{d * hi:.4f})'")
        return g.one([first, second], f, "xt")
    if kind in ("push_up", "push_down"):
        first, second = (a, b) if kind == "push_up" else (b, a)
        y = f"{H}*{_ease(p)}" if kind == "push_up" else f"{H}*(1-{_ease(p)})"
        return g.one([first, second], ["vstack=inputs=2", f"crop=w={W}:h={H}:x=0:y='{y}'"], "xt")
    if kind == "zoom":
        q = f"min(1,in/{max(1, nd)})"
        zp = f":x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s={W}x{H}:fps={rate}"
        a = g.one(a, [f"zoompan=z='1+0.9*{q}*{q}'{zp}", "setsar=1", "format=yuv420p"], "xz")
        b = g.one(b, [f"zoompan=z='1+0.45*(1-{q})*(1-{q})'{zp}", "setsar=1", "format=yuv420p"], "xz")
        return g.one([a, b], f"xfade=transition=fade:duration={d:.5f}:offset=0", "xt")
    if kind == "glitch":
        half = max(1, nd // 2)
        s = max(4, int(W * 0.012))
        third = max(1, nd // 3)
        x = g.one([b, a], f"overlay=0:0:enable='lt(n,{half})':eof_action=pass", "xt")
        return g.one(x, [f"rgbashift=rh=-{s}:bh={s}:enable='lt(n,{third})'",
                         f"rgbashift=rh={2 * s}:bh=-{2 * s}:gv={max(2, s // 2)}:enable='between(n,{third},{2 * third})'",
                         f"rgbashift=rh=-{s}:bv={max(2, s // 2)}:enable='gt(n,{2 * third})'",
                         "noise=alls=22:allf=t", "format=yuv420p"], "xt")
    name = _XFADE.get(kind, "fade")
    if name != "fade" and f" {name} " not in _xfade_names(ffmpeg):
        name = "fade"          # FFmpeg antigo sem essa forma
    return g.one([a, b], f"xfade=transition={name}:duration={d:.5f}:offset=0", "xt")


# ---------------------------------------------------------------------------
# Emendas: qual transição usar em cada corte do vídeo
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class JoinStyle:
    label: str
    hint: str
    audio: float                                # crossfade de som em todo corte (s)
    inside: tuple[str, float]                   # corte dentro do mesmo lance
    near: tuple[tuple[str, float], ...]         # entre lances da mesma parte do jogo
    far: tuple[tuple[str, float], ...]          # entre partes distantes (outra luta, outro round)


JOIN_STYLES: dict[str, JoinStyle] = {
    "suave": JoinStyle("Suave", "Dissolver curto entre os lances e o som sempre misturado. Bom para vídeo longo.",
                       0.35, ("dissolve", 0.15), (("dissolve", 0.35),), (("dissolve", 0.6),)),
    "dinamico": JoinStyle("Dinâmico", "Zoom, chicote e flash alternados entre os lances. Bom para montagem.",
                          0.2, ("cut", 0.0), (("zoom", 0.35), ("whip", 0.3), ("flash", 0.25)),
                          (("whip", 0.3), ("zoom", 0.35), ("glitch", 0.25))),
    "cinema": JoinStyle("Cinema", "Escurece entre as partes e dissolve entre os lances. Bom para trailer.",
                        0.45, ("dissolve", 0.2), (("dissolve", 0.6),), (("black", 0.8),)),
    "seco": JoinStyle("Seco", "Cortes diretos. Só o som se mistura um pouco, para não estalar.",
                      0.08, ("cut", 0.0), (("cut", 0.0),), (("cut", 0.0),)),
}
JOIN_DEFAULT = "suave"
AUDIO_XFADE_MAX = 1.5
FAR_GAP = 45.0          # segundos de gravação pulados que já contam como outra parte do jogo


def joins_of(project: dict) -> dict:
    """{'style', 'audio'} do projeto; projetos antigos (sem isso) ganham o som suave."""
    j = project.get("joins") or {}
    style = j.get("style") if j.get("style") in JOIN_STYLES else JOIN_DEFAULT
    try:
        audio = float(j.get("audio", JOIN_STYLES[style].audio))
    except (TypeError, ValueError):
        audio = JOIN_STYLES[style].audio
    out = {"style": style, "audio": round(min(AUDIO_XFADE_MAX, max(0.0, audio if audio == audio else 0.0)), 3)}
    if j.get("user"):
        out["user"] = True          # escolhido à mão: uma nova pré-edição respeita
    return out


def set_transition(c: dict, kind: str, dur: float, auto: bool = False) -> None:
    for k in ("transition", "transition_dur", "tr_auto"):
        c.pop(k, None)
    if kind != "cut":
        c["transition"], c["transition_dur"] = kind, round(float(dur), 3)
    if auto:
        c["tr_auto"] = True


def is_source(c: dict) -> bool:
    """Clipe da gravação principal (não é quadro congelado nem mídia importada)."""
    return not c.get("freeze") and not c.get("media")


def contiguous(a: dict, b: dict) -> bool:
    return is_source(a) and is_source(b) and abs(float(a["end"]) - float(b["start"])) < 0.02


def apply_joins(clips: list[dict], style: str, only_auto: bool = False) -> int:
    """Põe em cada corte a transição do estilo. Devolve quantos cortes mudaram.

    `only_auto` preserva as transições escolhidas à mão."""
    st = JOIN_STYLES[style]
    n = i_near = i_far = 0
    prev = None
    for c in clips:
        if not c.get("enabled", True):
            continue
        if prev is None:
            prev = c
            continue
        before = (c.get("transition"), c.get("transition_dur"))
        by_hand = bool(c.get("transition")) and not c.get("tr_auto")
        if not (only_auto and by_hand):
            if same_image(prev, c):
                set_transition(c, "cut", 0)          # a imagem continua: não há corte para suavizar
            else:
                L = _length(c)
                same = c.get("group") and c.get("group") == prev.get("group")
                if prev.get("kind") == "teaser" and c.get("kind") != "teaser" and style in ("suave", "dinamico"):
                    kind, d = "flash", 0.3       # gancho de abertura -> começo da história
                elif same:
                    kind, d = st.inside
                elif is_source(prev) and is_source(c) and abs(float(c["start"]) - float(prev["end"])) < FAR_GAP:
                    kind, d = st.near[i_near % len(st.near)]
                    i_near += 1
                else:
                    kind, d = st.far[i_far % len(st.far)]
                    i_far += 1
                set_transition(c, kind, min(d, max(0.05, 0.4 * L)), auto=kind != "cut")
        n += (c.get("transition"), c.get("transition_dur")) != before
        prev = c
    return n


def joint_keys(clips: list[dict]) -> set[str]:
    """Os cortes de verdade da sequência, pelos clipes e pelos pontos da gravação que se encontram."""
    out, prev = set(), None
    for c in clips:
        if not c.get("enabled", True):
            continue
        if prev is not None and not same_image(prev, c):
            out |= set(_joint(prev, c))
        prev = c
    return out


def _joint(a: dict, b: dict) -> tuple[str, str]:
    return (f"{a.get('id')}>{b.get('id')}",
            f"{a.get('media')}@{float(a['end']):.2f}>{b.get('media')}@{float(b['start']):.2f}")


def smooth_new(clips: list[dict], before: set[str], style: str) -> int:
    """Cortes que nasceram numa edição (clipe apagado, aparado, colado) ganham a transição do estilo.

    Os que já existiam ficam como estão, inclusive os cortes secos escolhidos à mão."""
    n, prev = 0, None
    for c in clips:
        if not c.get("enabled", True):
            continue
        if prev is not None and not c.get("transition") and not same_image(prev, c) and not before & set(_joint(prev, c)):
            pair = [dict(prev), dict(c)]
            apply_joins(pair, style)
            if pair[1].get("transition"):
                set_transition(c, pair[1]["transition"], pair[1]["transition_dur"], auto=True)
                n += 1
        prev = c
    return n


def _length(c: dict) -> float:
    if c.get("freeze"):
        return float(c.get("hold", 1.0) or 1.0)
    return max(0.05, (float(c["end"]) - float(c["start"])) / max(0.1, float(c.get("speed", 1.0) or 1.0)))


def same_image(a: dict, b: dict) -> bool:
    """A imagem não muda de lugar entre os dois clipes: divisão sem corte, ou quadro congelado no meio de um lance."""
    if a.get("media") != b.get("media"):
        return False
    if not (a.get("freeze") or b.get("freeze")):
        return abs(float(a["end"]) - float(b["start"])) < 0.02
    ta = float(a["start"] if a.get("freeze") else a["end"])
    return abs(ta - float(b["start"])) < 0.12
