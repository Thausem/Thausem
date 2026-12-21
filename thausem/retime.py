"""Velocidade dos clipes: rampas e mapeamento tempo-da-origem -> tempo-de-saída.

Um clipe tem `speed` (velocidade no miolo) e `ramp` (segundos de origem
gastos para ir de 1x até `speed` no começo e voltar a 1x no fim). A rampa é
feita em degraus curtos (curva suave), cada degrau com velocidade constante —
o que o FFmpeg renderiza com precisão de quadro.
"""

from __future__ import annotations

from dataclasses import dataclass

RAMP_STEPS = 4          # máximo de degraus por lado (degraus de ~0,08 s ou mais)
FREEZE_SPAN = 0.05      # trecho da origem guardado num quadro congelado


@dataclass
class Piece:
    start: float   # tempo na origem
    end: float
    speed: float

    @property
    def out_len(self) -> float:
        return max(0.0, (self.end - self.start) / self.speed)


def _smooth(x: float) -> float:
    return x * x * (3 - 2 * x)


def freeze_hold(clip: dict) -> float:
    return min(10.0, max(0.1, float(clip.get("hold", 1.0) or 1.0)))


def clip_pieces(clip: dict) -> list[Piece]:
    s, e = float(clip["start"]), float(clip["end"])
    if clip.get("freeze"):
        # Quadro congelado: um pedaço mínimo da origem esticado até `hold` segundos.
        e = s + FREEZE_SPAN
        return [Piece(s, e, FREEZE_SPAN / freeze_hold(clip))]
    speed = max(0.1, float(clip.get("speed", 1.0) or 1.0))
    ramp = max(0.0, float(clip.get("ramp", 0.0) or 0.0))
    if e <= s:
        return []
    if abs(speed - 1.0) < 1e-3 or ramp <= 0:
        return [Piece(s, e, speed)]
    r = min(ramp, (e - s) / 3)
    if r < 0.08:
        return [Piece(s, e, speed)]
    steps = max(1, min(RAMP_STEPS, int(round(r / 0.08))))
    step = r / steps
    speeds = [1 + (speed - 1) * _smooth((k + 0.5) / steps) for k in range(steps)]
    pieces = [Piece(s + k * step, s + (k + 1) * step, v) for k, v in enumerate(speeds)]
    pieces.append(Piece(s + r, e - r, speed))
    pieces += [Piece(e - r + k * step, e - r + (k + 1) * step, v) for k, v in enumerate(reversed(speeds))]
    return [p for p in pieces if p.end - p.start > 1e-4]


def clip_out_length(clip: dict) -> float:
    return sum(p.out_len for p in clip_pieces(clip))


def timeline_length(clips: list[dict]) -> float:
    return sum(clip_out_length(c) for c in clips if c.get("enabled", True))


def src_to_out_in_clip(clip: dict, t: float) -> float | None:
    """Tempo de saída (relativo ao início do clipe) de um instante da origem."""
    if clip.get("freeze") or clip.get("media"):
        return None     # o quadro congelado repete um instante; a mídia importada não é da gravação
    if not (clip["start"] - 1e-6 <= t <= clip["end"] + 1e-6):
        return None
    acc = 0.0
    for p in clip_pieces(clip):
        if t <= p.end + 1e-9:
            return acc + max(0.0, t - p.start) / p.speed
        acc += p.out_len
    return acc


def sequence(clips: list[dict]) -> list[tuple[dict, float, float]]:
    """(clipe, início na saída, fim na saída) para os clipes habilitados, em ordem."""
    out = []
    t = 0.0
    for c in clips:
        if not c.get("enabled", True):
            continue
        L = clip_out_length(c)
        if L <= 0:
            continue
        out.append((c, t, t + L))
        t += L
    return out


def src_to_out(clips: list[dict], t: float) -> list[float]:
    """Todos os instantes de saída em que o instante `t` da origem aparece."""
    res = []
    for c, o0, _ in sequence(clips):
        r = src_to_out_in_clip(c, t)
        if r is not None:
            res.append(o0 + r)
    return res
