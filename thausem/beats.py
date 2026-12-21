"""Música: andamento (BPM), batidas, o "drop" e cortes no tempo da batida.

- Envelope de ataques: fluxo espectral (aumento de energia por banda).
- Andamento: autocorrelação do envelope com preferência perto de 120 BPM.
- Batidas: programação dinâmica (Ellis, 2007) — batidas fortes e regulares.
- Drop: maior subida sustentada de energia (onde a música "explode").
- Sincronia: cada corte seco da linha do tempo anda até a batida mais próxima
  (no máximo ±0,35 s), mexendo só no fim do clipe anterior ao corte.
"""

from __future__ import annotations

import numpy as np

from . import media
from .retime import clip_out_length

SR = 22050
HOP = 512
NFFT = 2048


def onset_envelope(x: np.ndarray, sr: int = SR) -> tuple[np.ndarray, float]:
    if x.size < NFFT:
        return np.zeros(1), sr / HOP
    n = 1 + (x.size - NFFT) // HOP
    idx = np.arange(NFFT)[None, :] + HOP * np.arange(n)[:, None]
    frames = x[idx] * np.hanning(NFFT)[None, :]
    mag = np.abs(np.fft.rfft(frames, axis=1))
    # Bandas em escala aproximadamente logarítmica (graves e médios pesam mais na batida).
    edges = np.unique(np.geomspace(2, mag.shape[1] - 1, 48).astype(int))
    bands = np.add.reduceat(mag, edges, axis=1)
    logb = np.log1p(10 * bands)
    flux = np.maximum(0, np.diff(logb, axis=0)).sum(axis=1)
    flux = np.concatenate([[0], flux])
    flux -= np.convolve(flux, np.ones(16) / 16, mode="same")   # remove a tendência lenta
    flux = np.maximum(flux, 0)
    if flux.max() > 0:
        flux /= flux.max()
    # O quadro i começa em i*HOP, mas o fluxo só sobe quando o ataque chega
    # a ~3/4 da janela de Hann: sem compensar, as batidas saem ~70 ms adiantadas.
    lag = int(round(0.75 * NFFT / HOP))
    return np.concatenate([np.zeros(lag), flux]), sr / HOP


def estimate_tempo(env: np.ndarray, fps: float, lo: float = 60, hi: float = 200) -> float:
    if env.size < fps * 4:
        return 120.0
    e = env - env.mean()
    ac = np.correlate(e, e, mode="full")[e.size - 1:]
    lags = np.arange(ac.size)
    bpm = np.where(lags > 0, 60 * fps / np.maximum(lags, 1), 0)
    valid = (bpm >= lo) & (bpm <= hi)
    if not valid.any():
        return 120.0
    prior = np.exp(-0.5 * (np.log2(np.maximum(bpm, 1e-6) / 120.0) / 0.9) ** 2)
    score = np.where(valid, ac * prior, -np.inf)
    lag = int(np.argmax(score))
    # Refina com interpolação parabólica.
    if 1 <= lag < ac.size - 1:
        a, b, c = ac[lag - 1], ac[lag], ac[lag + 1]
        den = a - 2 * b + c
        lag_f = lag + (0.5 * (a - c) / den if den != 0 else 0)
    else:
        lag_f = float(lag)
    return float(60 * fps / lag_f)


def track_beats(env: np.ndarray, fps: float, bpm: float, tightness: float = 100.0) -> np.ndarray:
    period = 60 * fps / bpm
    n = env.size
    score = env.astype(float).copy()
    back = -np.ones(n, dtype=int)
    lo, hi = int(round(period / 2)), int(round(period * 2))
    for t in range(n):
        a, b = max(0, t - hi), t - lo
        if b <= a:
            continue
        prev = np.arange(a, b)
        cost = -tightness * np.log((t - prev) / period) ** 2
        cand = score[prev] + cost
        j = int(np.argmax(cand))
        score[t] = env[t] + cand[j]
        back[t] = prev[j]
    # Última batida: a de maior pontuação no último período.
    tail = max(0, n - int(round(period)))
    t = tail + int(np.argmax(score[tail:])) if n else 0
    beats = []
    while t >= 0:
        beats.append(t)
        t = back[t]
    return np.array(beats[::-1], dtype=float) / fps


def find_drop(x: np.ndarray, sr: int = SR) -> float | None:
    """Instante (s) da maior subida sustentada de energia."""
    win = int(sr * 0.5)
    if x.size < win * 8:
        return None
    m = x.size // win
    rms = np.sqrt((x[: m * win].reshape(m, win) ** 2).mean(axis=1) + 1e-12)
    db = 20 * np.log10(rms)
    k = 6   # compara 3 s antes com 3 s depois
    best, best_i = 0.0, None
    for i in range(k, m - k):
        rise = db[i: i + k].mean() - db[i - k: i].mean()
        if rise > best:
            best, best_i = rise, i
    if best_i is None or best < 3.0:
        return None
    return best_i * win / sr


def analyze_music(path: str) -> dict:
    x = media.read_audio(path, SR, 0, 1)
    env, fps = onset_envelope(x)
    bpm = estimate_tempo(env, fps)
    beats = track_beats(env, fps, bpm)
    drop = find_drop(x)
    return {"bpm": round(bpm, 1), "beats": [round(float(b), 3) for b in beats],
            "duration": round(x.size / SR, 2), "drop": round(drop, 2) if drop is not None else None}


def hard_cuts(clips: list[dict]) -> list[int]:
    """Índices i em que há corte seco entre o clipe i e o próximo habilitado."""
    en = [i for i, c in enumerate(clips) if c.get("enabled", True)]
    cuts = []
    for a, b in zip(en, en[1:]):
        if abs(clips[a]["end"] - clips[b]["start"]) > 1e-3:
            cuts.append(a)
    return cuts


def snap_to_beats(clips: list[dict], beats: list[float], offset: float = 0.0,
                  tolerance: float = 0.35, duration: float | None = None) -> int:
    """Move os cortes secos para a batida mais próxima. Devolve quantos cortes mudaram."""
    if not beats:
        return 0
    out_beats = np.array(beats, dtype=float) - offset
    out_beats = out_beats[out_beats > 0.3]
    if out_beats.size == 0:
        return 0
    changed = 0
    cut_set = set(hard_cuts(clips))
    t = 0.0
    for i, c in enumerate(clips):
        if not c.get("enabled", True):
            continue
        L = clip_out_length(c)
        end_t = t + L
        if i in cut_set and abs(c.get("speed", 1.0) - 1.0) < 1e-6 and c.get("zoom", 1.0) <= 1.0 \
                and not c.get("freeze") and not c.get("media"):
            j = int(np.argmin(np.abs(out_beats - end_t)))
            delta = float(out_beats[j] - end_t)
            if 0.02 < abs(delta) <= tolerance:
                new_end = c["end"] + delta
                if duration is not None:
                    new_end = min(duration, new_end)
                if new_end - c["start"] >= 0.5:
                    c["end"] = round(new_end, 3)
                    changed += 1
                    end_t = t + clip_out_length(c)
        t = end_t
    return changed


def climax_time(clips: list[dict]) -> float | None:
    """Tempo de saída do lance principal (clipe com efeito de maior nota)."""
    t, best, best_t = 0.0, -1.0, None
    for c in clips:
        if not c.get("enabled", True):
            continue
        if c.get("fx_t") is not None and c.get("score", 0) >= best:
            best, best_t = c.get("score", 0), t
        t += clip_out_length(c)
    return best_t


def suggest_offset(music: dict, clips: list[dict]) -> float:
    """Início da música para o drop cair no lance principal."""
    drop, ct = music.get("drop"), climax_time(clips)
    if drop is None or ct is None:
        return 0.0
    return round(max(0.0, drop - ct), 2)
