"""Análise do vídeo: extrai sinais por janela de tempo.

Sinais (todos amostrados numa grade fixa de HOP segundos):
  loudness   volume RMS em dB
  transient  fluxo espectral em 1,5–8 kHz (tiros, habilidades, explosões)
  motion     diferença média entre quadros (ação, flicks, movimentação)
  scene      diferença de histograma (troca de cena / câmera)
  regions    atividade em regiões do HUD (kill feed, anúncios) já descontado
             o movimento global, e proporção de pixels vermelhos (no CS2 os
             abates do próprio jogador aparecem com borda vermelha no feed)
  luma/sat   brilho e saturação médios (correção de cor e detecção de morte)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from . import media
from .profiles import Profile, Region

HOP = 0.25                     # segundos por amostra
FRAME_W, FRAME_H = 192, 108    # resolução usada na análise
AUDIO_SR = 16000

ProgressFn = Callable[[float, str], None]


@dataclass
class Analysis:
    hop: float
    duration: float
    loudness: np.ndarray
    transient: np.ndarray
    motion: np.ndarray
    scene: np.ndarray
    luma: np.ndarray
    sat: np.ndarray
    region_diff: dict[str, np.ndarray]
    region_red: dict[str, np.ndarray]

    @property
    def n(self) -> int:
        return len(self.loudness)

    def save(self, path: str | Path) -> None:
        arrays = {
            "meta": np.array([self.hop, self.duration], dtype=np.float64),
            "loudness": self.loudness, "transient": self.transient,
            "motion": self.motion, "scene": self.scene,
            "luma": self.luma, "sat": self.sat,
        }
        for k, v in self.region_diff.items():
            arrays[f"rd__{k}"] = v
        for k, v in self.region_red.items():
            arrays[f"rr__{k}"] = v
        np.savez_compressed(path, **arrays)

    @classmethod
    def load(cls, path: str | Path) -> "Analysis":
        z = np.load(path)
        hop, duration = z["meta"].tolist()
        rd = {k[4:]: z[k] for k in z.files if k.startswith("rd__")}
        rr = {k[4:]: z[k] for k in z.files if k.startswith("rr__")}
        return cls(hop, duration, z["loudness"], z["transient"], z["motion"],
                   z["scene"], z["luma"], z["sat"], rd, rr)


# ---------------------------------------------------------------------------
# Utilidades numéricas
# ---------------------------------------------------------------------------

def norm01(x: np.ndarray, lo_pct: float = 50.0, hi_pct: float = 98.0) -> np.ndarray:
    """Normalização robusta: mediana -> 0, percentil alto -> 1."""
    x = np.asarray(x, dtype=np.float64)
    if x.size == 0:
        return x
    lo, hi = np.percentile(x, lo_pct), np.percentile(x, hi_pct)
    if hi - lo < 1e-9:
        return np.zeros_like(x)
    return np.clip((x - lo) / (hi - lo), 0.0, 1.0)


def smooth(x: np.ndarray, seconds: float, hop: float = HOP) -> np.ndarray:
    n = max(1, int(round(seconds / hop)))
    if n <= 1 or len(x) == 0:
        return np.asarray(x, dtype=np.float64)
    k = np.hanning(n + 2)[1:-1]
    k /= k.sum()
    return np.convolve(x, k, mode="same")


def _fit(x: np.ndarray, n: int, fill: float = 0.0) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    if len(x) >= n:
        return x[:n]
    return np.concatenate([x, np.full(n - len(x), fill if len(x) == 0 else x[-1])])


# ---------------------------------------------------------------------------
# Áudio
# ---------------------------------------------------------------------------

def audio_features(samples: np.ndarray, n: int, sr: int = AUDIO_SR) -> tuple[np.ndarray, np.ndarray]:
    hop_s = int(sr * HOP)
    loud = np.full(n, -90.0)
    trans = np.zeros(n)
    if samples.size == 0:
        return loud, trans

    # Volume (dB RMS) por janela.
    m = min(n, samples.size // hop_s)
    if m > 0:
        blocks = samples[: m * hop_s].reshape(m, hop_s).astype(np.float64)
        rms = np.sqrt(np.mean(blocks ** 2, axis=1) + 1e-12)
        loud[:m] = 20 * np.log10(rms + 1e-9)

    # Fluxo espectral na banda de ataques, processado em blocos para poupar memória.
    n_fft, step = 1024, 512
    freqs = np.fft.rfftfreq(n_fft, 1 / sr)
    band = (freqs >= 1500) & (freqs <= 8000)
    window = np.hanning(n_fft).astype(np.float32)
    chunk = sr * 60  # 60 s
    prev_mag = None
    flux_t: list[np.ndarray] = []
    flux_v: list[np.ndarray] = []
    for start in range(0, samples.size, chunk):
        seg = samples[start: start + chunk + n_fft]
        if seg.size < n_fft:
            break
        count = 1 + (seg.size - n_fft) // step
        count = min(count, chunk // step)
        idx = np.arange(n_fft)[None, :] + step * np.arange(count)[:, None]
        frames = seg[idx] * window
        mag = np.log1p(np.abs(np.fft.rfft(frames, axis=1))[:, band] * 10)
        if prev_mag is not None:
            mag_all = np.vstack([prev_mag[None, :], mag])
        else:
            mag_all = np.vstack([mag[:1], mag])
        diff = np.maximum(mag_all[1:] - mag_all[:-1], 0).sum(axis=1)
        prev_mag = mag[-1]
        flux_t.append((start + step * np.arange(count) + n_fft / 2) / sr)
        flux_v.append(diff)
    if flux_t:
        t = np.concatenate(flux_t)
        v = np.concatenate(flux_v)
        bins = np.minimum((t / HOP).astype(int), n - 1)
        np.maximum.at(trans, bins, v)
    return loud, trans


# ---------------------------------------------------------------------------
# Vídeo
# ---------------------------------------------------------------------------

def _rect(region: Region) -> tuple[slice, slice]:
    x0 = int(round(region.x * FRAME_W))
    y0 = int(round(region.y * FRAME_H))
    x1 = max(x0 + 2, int(round((region.x + region.w) * FRAME_W)))
    y1 = max(y0 + 2, int(round((region.y + region.h) * FRAME_H)))
    return slice(y0, min(y1, FRAME_H)), slice(x0, min(x1, FRAME_W))


def all_regions(profiles: list[Profile]) -> list[Region]:
    seen: dict[str, Region] = {}
    for p in profiles:
        for r in p.regions:
            key = f"{p.key}.{r.name}"
            seen[key] = Region(key, r.x, r.y, r.w, r.h, r.weight)
    return list(seen.values())


def video_features(path: str | Path, n: int, regions: list[Region],
                   progress: ProgressFn | None = None, duration: float = 0.0):
    motion = np.zeros(n)
    scene = np.zeros(n)
    luma = np.zeros(n)
    sat = np.zeros(n)
    rdiff = {r.name: np.zeros(n) for r in regions}
    rred = {r.name: np.zeros(n) for r in regions}
    rects = {r.name: _rect(r) for r in regions}

    prev = None
    prev_hist = None
    i = 0
    for frame in media.iter_frames(path, 1.0 / HOP, FRAME_W, FRAME_H):
        if i >= n:
            break
        f = frame.astype(np.float32)
        gray = 0.299 * f[..., 0] + 0.587 * f[..., 1] + 0.114 * f[..., 2]
        mx = f.max(axis=2)
        mn = f.min(axis=2)
        luma[i] = gray.mean() / 255.0
        sat[i] = float(np.mean((mx - mn) / (mx + 1e-6)))
        hist = np.histogram(gray, bins=32, range=(0, 255))[0].astype(np.float64)
        hist /= hist.sum() + 1e-9
        red = (f[..., 0] > 150) & (f[..., 1] < 90) & (f[..., 2] < 90)
        if prev is not None:
            d = np.abs(gray - prev)
            g = float(d.mean())
            motion[i] = g
            scene[i] = 0.5 * float(np.abs(hist - prev_hist).sum())
            for name, (sy, sx) in rects.items():
                # Atividade da região acima do movimento global da tela.
                rdiff[name][i] = max(0.0, float(d[sy, sx].mean()) - 0.8 * g)
        for name, (sy, sx) in rects.items():
            rred[name][i] = float(red[sy, sx].mean())
        prev, prev_hist = gray, hist
        i += 1
        if progress and i % 40 == 0 and n:
            progress(min(0.99, i / n), "Analisando imagem")
    # Preenche o final caso o decodificador entregue menos quadros.
    if 0 < i < n:
        for arr in [motion, scene, luma, sat, *rdiff.values(), *rred.values()]:
            arr[i:] = arr[i - 1]
    return motion, scene, luma, sat, rdiff, rred


def analyze(path: str | Path, info: dict, profiles: list[Profile],
            progress: ProgressFn | None = None) -> Analysis:
    duration = float(info["duration"])
    n = max(1, int(math.ceil(duration / HOP)))
    if progress:
        progress(0.0, "Lendo áudio")
    if info.get("has_audio"):
        samples = media.read_audio(path, AUDIO_SR)
    else:
        samples = np.zeros(0, dtype=np.float32)
    loud, trans = audio_features(samples, n)
    del samples

    def vprog(frac: float, msg: str) -> None:
        if progress:
            progress(0.15 + 0.85 * frac, msg)

    motion, scene, luma, sat, rdiff, rred = video_features(
        path, n, all_regions(profiles), vprog, duration)
    if progress:
        progress(1.0, "Análise concluída")
    return Analysis(HOP, duration, _fit(loud, n, -90), _fit(trans, n), motion,
                    scene, luma, sat, rdiff, rred)


# ---------------------------------------------------------------------------
# Score por modo
# ---------------------------------------------------------------------------

def hud_signal(a: Analysis, profile: Profile) -> np.ndarray:
    total = np.zeros(a.n)
    weight_sum = 0.0
    for r in profile.regions:
        key = f"{profile.key}.{r.name}"
        if key not in a.region_diff:
            continue
        sig = norm01(a.region_diff[key], 60, 99.5)
        red = a.region_red.get(key)
        if red is not None and "killfeed" in r.name:
            # Subida de pixels vermelhos no feed = abate do próprio jogador.
            rise = np.maximum(np.diff(red, prepend=red[:1]), 0)
            # Mantém o sinal por ~1 s (a entrada fica no feed alguns segundos).
            rise = np.convolve(rise, np.ones(4), mode="same")
            sig = np.maximum(sig, norm01(rise, 50, 99.5) * 1.0)
        total += r.weight * sig
        weight_sum += r.weight
    return total / weight_sum if weight_sum else total


def score(a: Analysis, profile: Profile) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Curva de "intensidade" 0..1 do vídeo segundo o modo escolhido."""
    loud = a.loudness.copy()
    loud[loud < -80] = np.median(loud) if loud.size else -90
    parts = {
        "loudness": norm01(loud, 40, 99),
        "transient": norm01(a.transient, 60, 99.5),
        "motion": norm01(a.motion, 40, 99),
        "scene": norm01(a.scene, 90, 99.9),
    }
    if profile.regions:
        parts["hud"] = hud_signal(a, profile)
    total = np.zeros(a.n)
    wsum = 0.0
    for k, w in profile.weights.items():
        if w and k in parts:
            total += w * parts[k]
            wsum += w
    if wsum:
        total /= wsum
    if profile.death_penalty > 0 and a.n > 8:
        # Tela cinza: saturação bem abaixo do normal do vídeo.
        base = np.median(a.sat)
        grey = np.clip((base * 0.55 - a.sat) / (base * 0.55 + 1e-6), 0, 1)
        grey = smooth(grey, 1.0, a.hop)
        parts["death"] = grey
        total = total * (1 - profile.death_penalty * np.clip(grey * 2, 0, 1))
    total = smooth(total, profile.smooth_seconds, a.hop)
    if total.max() > 0:
        total = total / total.max()
    return total, parts


def color_stats(a: Analysis) -> dict[str, float]:
    return {
        "luma_mean": float(np.mean(a.luma)) if a.n else 0.5,
        "luma_p95": float(np.percentile(a.luma, 95)) if a.n else 0.8,
        "luma_p05": float(np.percentile(a.luma, 5)) if a.n else 0.1,
        "sat_mean": float(np.mean(a.sat)) if a.n else 0.3,
    }
