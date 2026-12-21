"""Efeitos sonoros sintetizados (sem arquivos de terceiros).

São gerados uma vez com numpy e guardados no cache do workspace. O render
posiciona sozinho um whoosh antes de cada zoom/câmera lenta e um impacto no
instante do abate; os outros (subida, pop, ding) entram onde o usuário marcar.
O instante marcado é o "ponto de batida" do som: `LEAD` diz quanto antes dele
o arquivo começa (o whoosh e a subida terminam no ponto marcado).
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 48000
VERSION = 2


def _write_wav(path: Path, x: np.ndarray) -> None:
    x = np.clip(x, -1, 1)
    if x.ndim == 1:
        x = np.stack([x, x], axis=1)
    data = (x * 32767).astype("<i2").tobytes()
    tmp = path.with_suffix(".tmp")
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data)
    tmp.replace(path)


def _bandpass_sweep(noise: np.ndarray, f0: float, f1: float) -> np.ndarray:
    """Filtro passa-banda (biquad) com frequência central variando no tempo."""
    n = noise.size
    out = np.zeros(n)
    y1 = y2 = x1 = x2 = 0.0
    q = 1.4
    freqs = f0 * (f1 / f0) ** (np.linspace(0, 1, n) ** 1.5)
    for i in range(n):
        w0 = 2 * np.pi * freqs[i] / SR
        alpha = np.sin(w0) / (2 * q)
        b0, a0 = alpha, 1 + alpha
        a1, a2 = -2 * np.cos(w0), 1 - alpha
        x0 = noise[i]
        y0 = (b0 * x0 - b0 * x2 - a1 * y1 - a2 * y2) / a0
        out[i] = y0
        x2, x1 = x1, x0
        y2, y1 = y1, y0
    return out


def whoosh(seconds: float = 0.55, seed: int = 7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(SR * seconds)
    t = np.linspace(0, 1, n)
    base = _bandpass_sweep(rng.standard_normal(n), 300, 4200)
    env = np.sin(np.pi * np.clip(t / 0.85, 0, 1)) ** 1.6 * (t < 0.85) + 0
    env = np.maximum(env, 0) * np.exp(-((t - 0.7) ** 2) / 0.08)
    x = base * env
    left = x * (0.6 + 0.4 * t)          # leve movimento estéreo (esquerda -> direita)
    right = x * (1.0 - 0.4 * t)
    st = np.stack([left, right], axis=1)
    return st / (np.abs(st).max() + 1e-9) * 0.8


def impact(seconds: float = 0.7, seed: int = 11) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(SR * seconds)
    t = np.arange(n) / SR
    freq = 38 + 70 * np.exp(-t * 18)            # "thump" que desce de tom
    phase = 2 * np.pi * np.cumsum(freq) / SR
    body = np.sin(phase) * np.exp(-t * 6.5)
    click = rng.standard_normal(n) * np.exp(-t * 90) * 0.35
    x = np.tanh((body + click) * 1.6)
    return x / (np.abs(x).max() + 1e-9) * 0.9


def riser(seconds: float = 1.5, seed: int = 5) -> np.ndarray:
    """Subida de tensão: ruído filtrado subindo de tom + tom que sobe, termina no ápice."""
    rng = np.random.default_rng(seed)
    n = int(SR * seconds)
    t = np.linspace(0, 1, n)
    noise = _bandpass_sweep(rng.standard_normal(n), 200, 6000)
    freq = 180 * (2 ** (t * 2.2))
    tone = np.sin(2 * np.pi * np.cumsum(freq) / SR) * 0.35
    env = t ** 2.2 * (1 - np.clip((t - 0.97) / 0.03, 0, 1))
    x = (noise / (np.abs(noise).max() + 1e-9) + tone) * env
    return x / (np.abs(x).max() + 1e-9) * 0.75


def pop(seconds: float = 0.16) -> np.ndarray:
    """Pop curto para texto aparecendo."""
    n = int(SR * seconds)
    t = np.arange(n) / SR
    freq = 900 * np.exp(-t * 28) + 260
    x = np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 38)
    return x / (np.abs(x).max() + 1e-9) * 0.7


def ding(seconds: float = 1.1) -> np.ndarray:
    """Sino curto (dois parciais), bom para destaque/conquista."""
    n = int(SR * seconds)
    t = np.arange(n) / SR
    x = (np.sin(2 * np.pi * 1318.5 * t) + 0.5 * np.sin(2 * np.pi * 2637 * t) * np.exp(-t * 3)) * np.exp(-t * 4.5)
    x *= np.clip(t / 0.004, 0, 1)
    return x / (np.abs(x).max() + 1e-9) * 0.6


SOUNDS = {"whoosh": ("Whoosh", whoosh), "impact": ("Impacto", impact), "riser": ("Subida", riser),
          "pop": ("Pop", pop), "ding": ("Ding", ding)}
LEAD = {"whoosh": 0.42, "impact": 0.02, "riser": 1.46, "pop": 0.0, "ding": 0.0}


def ensure_assets(cache_dir: str | Path) -> dict[str, Path]:
    d = Path(cache_dir) / "sfx"
    d.mkdir(parents=True, exist_ok=True)
    out = {}
    for name, (_label, fn) in SOUNDS.items():
        p = d / f"{name}_v{VERSION}.wav"
        if not p.exists():
            _write_wav(p, fn())
        out[name] = p
    return out


def plan(fx_points: list[tuple[float, float]], duration: float) -> list[tuple[str, float]]:
    """(nome, instante de início na saída) para cada efeito.

    `fx_points`: (início do zoom/câmera lenta, instante do abate) na saída.
    """
    events = []
    for start, hit in fx_points:
        w = start - 0.42                      # whoosh termina quando o zoom entra
        if 0 <= w < duration:
            events.append(("whoosh", w))
        if 0 <= hit < duration:
            events.append(("impact", max(0.0, hit - 0.02)))
    events.sort(key=lambda e: e[1])
    return events
