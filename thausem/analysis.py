"""Análise do vídeo: sinais por janela de tempo, eventos de abate e tempo morto.

Grade fixa de HOP segundos. Sinais:
  loudness   volume RMS (dB)
  transient  fluxo espectral 1,5–8 kHz (tiros, habilidades, explosões)
  motion     diferença média entre quadros (ação, flicks)
  scene      diferença de histograma (troca de câmera)
  luma/sat   brilho e saturação (correção de cor, tela cinza da morte)
  sharp      nitidez (variância do Laplaciano) — escolha de thumbnails
  regiões    recortes do HUD em resolução maior: atividade, densidade de
             bordas (texto/ícones novos) e fração de vermelho (no CS2 os
             seus abates aparecem com contorno vermelho no kill feed)
"""

from __future__ import annotations

import json
import math
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from . import media
from .profiles import Profile, Region

HOP = 0.25
FRAME_H = 108
DETAIL_W = 320           # largura dos recortes de HUD
DETAIL_MAX_H = 160
AUDIO_SR = 16000
WAVE_PER_SECOND = 50

ProgressFn = Callable[[float, str], None]


# ---------------------------------------------------------------------------
# Utilidades numéricas
# ---------------------------------------------------------------------------

def norm01(x: np.ndarray, lo_pct: float = 50.0, hi_pct: float = 98.0) -> np.ndarray:
    """Normalização robusta: percentil baixo -> 0, percentil alto -> 1."""
    x = np.asarray(x, dtype=np.float64)
    if x.size == 0:
        return x
    lo, hi = np.percentile(x, lo_pct), np.percentile(x, hi_pct)
    if hi - lo < 1e-9:
        return np.zeros_like(x)
    return np.clip((x - lo) / (hi - lo), 0.0, 1.0)


def smooth(x: np.ndarray, seconds: float, hop: float = HOP) -> np.ndarray:
    n = max(1, int(round(seconds / hop)))
    x = np.asarray(x, dtype=np.float64)
    if n <= 1 or x.size == 0:
        return x
    k = np.hanning(n + 2)[1:-1]
    k /= k.sum()
    return np.convolve(x, k, mode="same")


def running_min_before(x: np.ndarray, k: int) -> np.ndarray:
    """min(x[t-k .. t-1]) — linha de base imediatamente anterior."""
    x = np.asarray(x, dtype=np.float64)
    if x.size == 0:
        return x
    pad = np.concatenate([np.full(k, x[0]), x])
    win = sliding_window_view(pad[:-1], k)
    return win.min(axis=1)[: x.size]


def rolling_median(x: np.ndarray, window: int) -> np.ndarray:
    """Mediana móvel aproximada (por blocos) — rápida para séries longas."""
    x = np.asarray(x, dtype=np.float64)
    n = x.size
    if n == 0 or window <= 1:
        return x.copy()
    d = max(1, window // 15)
    m = int(math.ceil(n / d))
    padded = np.concatenate([x, np.full(m * d - n, x[-1])])
    blocks = np.median(padded.reshape(m, d), axis=1)
    half = max(1, (window // d) // 2)
    bp = np.concatenate([np.full(half, blocks[0]), blocks, np.full(half, blocks[-1])])
    med = np.median(sliding_window_view(bp, 2 * half + 1), axis=1)[:m]
    return np.repeat(med, d)[:n]


def median3(x: np.ndarray) -> np.ndarray:
    if x.size < 3:
        return x
    p = np.concatenate([x[:1], x, x[-1:]])
    return np.median(sliding_window_view(p, 3), axis=1)


def _fit(x: np.ndarray, n: int, fill: float = 0.0) -> np.ndarray:
    x = np.asarray(x, dtype=np.float64)
    if len(x) >= n:
        return x[:n]
    return np.concatenate([x, np.full(n - len(x), fill if len(x) == 0 else x[-1])])


# ---------------------------------------------------------------------------
# Estrutura
# ---------------------------------------------------------------------------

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
    sharp: np.ndarray
    edge_global: np.ndarray
    region_diff: dict[str, np.ndarray]
    region_edge: dict[str, np.ndarray]
    region_red: dict[str, np.ndarray]
    meta: dict = field(default_factory=dict)

    @property
    def n(self) -> int:
        return len(self.loudness)

    def idx(self, t: float) -> int:
        return int(min(max(0, round(t / self.hop)), max(0, self.n - 1)))

    def save(self, path: str | Path) -> None:
        arrays = {
            "meta": np.array(json.dumps({**self.meta, "hop": self.hop, "duration": self.duration})),
            "loudness": self.loudness, "transient": self.transient, "motion": self.motion,
            "scene": self.scene, "luma": self.luma, "sat": self.sat, "sharp": self.sharp,
            "edge_global": self.edge_global,
        }
        for k, v in self.region_diff.items():
            arrays[f"rd__{k}"] = v
        for k, v in self.region_edge.items():
            arrays[f"re__{k}"] = v
        for k, v in self.region_red.items():
            arrays[f"rr__{k}"] = v
        np.savez_compressed(path, **arrays)

    @classmethod
    def load(cls, path: str | Path) -> "Analysis":
        z = np.load(path, allow_pickle=False)
        meta = json.loads(str(z["meta"]))
        get = lambda k: z[k] if k in z.files else np.zeros(len(z["loudness"]))  # noqa: E731
        return cls(
            meta["hop"], meta["duration"], z["loudness"], z["transient"], z["motion"], z["scene"],
            z["luma"], z["sat"], get("sharp"), get("edge_global"),
            {k[4:]: z[k] for k in z.files if k.startswith("rd__")},
            {k[4:]: z[k] for k in z.files if k.startswith("re__")},
            {k[4:]: z[k] for k in z.files if k.startswith("rr__")},
            meta,
        )


# ---------------------------------------------------------------------------
# Regiões do HUD
# ---------------------------------------------------------------------------

def all_regions(profiles: list[Profile]) -> list[Region]:
    out: dict[str, Region] = {}
    for p in profiles:
        for r in p.regions:
            out[f"{p.key}.{r.name}"] = Region(f"{p.key}.{r.name}", r.x, r.y, r.w, r.h, r.weight,
                                              r.anchor, r.role)
    return list(out.values())


def region_rect(r: Region, width: float, height: float) -> tuple[int, int, int, int]:
    """Retângulo (x, y, w, h) em pixels numa tela width x height."""
    wref = height * 16 / 9
    w = r.w * wref
    if r.anchor == "right":
        x = width - (1 - r.x) * wref
    elif r.anchor == "left":
        x = r.x * wref
    else:
        x = width / 2 + (r.x - 0.5) * wref
    x = max(0.0, min(width - 4, x))
    w = max(4.0, min(width - x, w))
    y = max(0.0, min(height - 4, r.y * height))
    h = max(4.0, min(height - y, r.h * height))
    return int(x), int(y), int(w), int(h)


def _detail_size(rw: int, rh: int) -> tuple[int, int]:
    scale = min(DETAIL_W / rw, DETAIL_MAX_H / rh)
    return max(8, int(rw * scale) // 2 * 2), max(8, int(rh * scale) // 2 * 2)


def frame_layout(info: dict, regions: list[Region]) -> dict:
    """Monta um único quadro bruto: tela inteira pequena + recortes do HUD."""
    fw, fh = media.analysis_size(info, FRAME_H)
    width = max(DETAIL_W, fw)
    parts = [("__frame__", fw, fh, None)]
    for r in regions:
        if r.role == "center":
            continue
        rect = region_rect(r, info["width"], info["height"])
        dw, dh = _detail_size(rect[2], rect[3])
        parts.append((r.name, dw, dh, rect))
    total_h = sum(p[2] for p in parts)
    return {"width": width, "height": total_h, "parts": parts, "frame": (fw, fh)}


def _filter_for_layout(layout: dict, fps: float, hdr: bool) -> str:
    W = layout["width"]
    parts = layout["parts"]
    pre = f"fps={fps}"
    if hdr:
        pre += "," + media.tonemap_filter()
    chains = [f"[0:v]{pre},split={len(parts)}" + "".join(f"[s{i}]" for i in range(len(parts)))]
    labels = []
    for i, (name, w, h, rect) in enumerate(parts):
        crop = "" if rect is None else f"crop={rect[2]}:{rect[3]}:{rect[0]}:{rect[1]},"
        chains.append(f"[s{i}]{crop}scale={w}:{h}:flags=area,pad={W}:{h}:0:0:black[p{i}]")
        labels.append(f"[p{i}]")
    if len(parts) == 1:
        chains.append(f"{labels[0]}null[out]")
    else:
        chains.append("".join(labels) + f"vstack=inputs={len(parts)}[out]")
    return ";".join(chains)


# ---------------------------------------------------------------------------
# Áudio
# ---------------------------------------------------------------------------

def audio_features(samples: np.ndarray, n: int, sr: int = AUDIO_SR) -> tuple[np.ndarray, np.ndarray]:
    hop_s = int(sr * HOP)
    loud = np.full(n, -90.0)
    trans = np.zeros(n)
    if samples.size == 0:
        return loud, trans
    m = min(n, samples.size // hop_s)
    if m > 0:
        blocks = samples[: m * hop_s].reshape(m, hop_s).astype(np.float64)
        rms = np.sqrt(np.mean(blocks ** 2, axis=1) + 1e-12)
        loud[:m] = 20 * np.log10(rms + 1e-9)
    n_fft, step = 1024, 512
    freqs = np.fft.rfftfreq(n_fft, 1 / sr)
    band = (freqs >= 1500) & (freqs <= 8000)
    window = np.hanning(n_fft).astype(np.float32)
    chunk = step * 1875  # 60 s a 16 kHz (múltiplo exato do passo)
    prev = None
    ts, vs = [], []
    for start in range(0, samples.size, chunk):
        seg = samples[start: start + chunk + n_fft]
        if seg.size < n_fft:
            break
        count = min(1 + (seg.size - n_fft) // step, chunk // step)
        idx = np.arange(n_fft)[None, :] + step * np.arange(count)[:, None]
        mag = np.log1p(np.abs(np.fft.rfft(seg[idx] * window, axis=1))[:, band] * 10)
        allm = np.vstack([(prev if prev is not None else mag[0])[None, :], mag])
        vs.append(np.maximum(allm[1:] - allm[:-1], 0).sum(axis=1))
        ts.append((start + step * np.arange(count) + n_fft / 2) / sr)
        prev = mag[-1]
    if ts:
        bins = np.minimum((np.concatenate(ts) / HOP).astype(int), n - 1)
        np.maximum.at(trans, bins, np.concatenate(vs))
    return loud, trans


def channel_check(stereo: np.ndarray) -> dict:
    """Detecta microfone gravado só num canal (erro comum no OBS)."""
    if stereo.ndim != 2 or stereo.shape[1] < 2 or stereo.shape[0] == 0:
        return {"mono_fix": None, "balance_db": 0.0}
    rms = np.sqrt(np.mean(stereo.astype(np.float64) ** 2, axis=0) + 1e-12)
    db = 20 * np.log10(rms + 1e-12)
    diff = float(db[0] - db[1])
    fix = None
    if abs(diff) > 25 and max(db) > -60:
        fix = "left" if diff > 0 else "right"
    return {"mono_fix": fix, "balance_db": round(diff, 1)}


# ---------------------------------------------------------------------------
# Análise principal
# ---------------------------------------------------------------------------

def analyze(path: str | Path, info: dict, profiles: list[Profile],
            progress: ProgressFn | None = None, audio_track: int = 0,
            wave_path: str | Path | None = None) -> Analysis:
    duration = float(info["duration"])
    n = max(1, int(math.ceil(duration / HOP)))
    meta: dict = {"audio_track": audio_track}
    if progress:
        progress(0.0, "Lendo áudio")
    samples = np.zeros(0, dtype=np.float32)
    if info.get("has_audio"):
        tracks = info.get("audio_tracks") or [{"channels": 2}]
        tr = min(audio_track, len(tracks) - 1)
        stereo = media.read_audio(path, AUDIO_SR, track=tr, channels=2)
        meta.update(channel_check(stereo))
        if meta["mono_fix"] == "left":
            samples = stereo[:, 0].copy()
        elif meta["mono_fix"] == "right":
            samples = stereo[:, 1].copy()
        else:
            samples = stereo.mean(axis=1).astype(np.float32) if stereo.size else samples
        del stereo
        if wave_path:
            Path(wave_path).write_bytes(media.waveform_peaks(samples, AUDIO_SR, WAVE_PER_SECOND))
    loud, trans = audio_features(samples, n)
    del samples

    regions = all_regions(profiles)
    layout = frame_layout(info, regions)
    W, H = layout["width"], layout["height"]
    fw, fh = layout["frame"]
    motion, scene = np.zeros(n), np.zeros(n)
    luma, sat, sharp, edge_g = np.zeros(n), np.zeros(n), np.zeros(n), np.zeros(n)
    black_pt, white_pt = np.zeros(n), np.ones(n)
    names = [p[0] for p in layout["parts"][1:]]
    rdiff = {k: np.zeros(n) for k in names}
    redge = {k: np.zeros(n) for k in names}
    rred = {k: np.zeros(n) for k in names}
    centers = [r for r in regions if r.role == "center"]
    for r in centers:
        rdiff[r.name] = np.zeros(n)
    center_rects = {r.name: region_rect(r, fw, fh) for r in centers}
    offsets = []
    y = 0
    for name, w, h, rect in layout["parts"]:
        offsets.append((name, y, w, h))
        y += h

    cmd = [media.ffmpeg_bin(), "-v", "error", *media.hwaccel_args(), "-i", str(path), "-an", "-sn",
           "-filter_complex", _filter_for_layout(layout, 1.0 / HOP, bool(info.get("hdr"))),
           "-map", "[out]", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
    err = media.Drain(proc.stderr)   # avisos do FFmpeg não podem encher o pipe e travar tudo
    frame_bytes = W * H * 3
    prev_gray = None
    prev_hist = None
    prev_parts: dict[str, np.ndarray] = {}
    i = 0
    try:
        assert proc.stdout is not None
        while i < n:
            buf = proc.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                break
            big = np.frombuffer(buf, dtype=np.uint8).reshape(H, W, 3)
            f = big[0:fh, 0:fw].astype(np.float32)
            gray = 0.299 * f[..., 0] + 0.587 * f[..., 1] + 0.114 * f[..., 2]
            mx, mn = f.max(axis=2), f.min(axis=2)
            luma[i] = gray.mean() / 255.0
            cdf = np.cumsum(np.bincount(np.clip(gray, 0, 255).astype(np.uint8).ravel(), minlength=256))
            cdf = cdf / cdf[-1]
            black_pt[i] = np.searchsorted(cdf, 0.005) / 255.0
            white_pt[i] = np.searchsorted(cdf, 0.995) / 255.0
            sat[i] = float(np.mean((mx - mn) / (mx + 1e-6)))
            lap = (4 * gray[1:-1, 1:-1] - gray[:-2, 1:-1] - gray[2:, 1:-1] - gray[1:-1, :-2] - gray[1:-1, 2:])
            sharp[i] = float(lap.var())
            gx = np.abs(np.diff(gray, axis=1))
            gy = np.abs(np.diff(gray, axis=0))
            edge_g[i] = float(gx.mean() + gy.mean())
            hist = np.histogram(gray, bins=32, range=(0, 255))[0].astype(np.float64)
            hist /= hist.sum() + 1e-9
            g = 0.0
            if prev_gray is not None:
                d = np.abs(gray - prev_gray)
                g = float(d.mean())
                motion[i] = g
                scene[i] = 0.5 * float(np.abs(hist - prev_hist).sum())
                for name, (x0, y0, w0, h0) in center_rects.items():
                    rdiff[name][i] = float(d[y0:y0 + h0, x0:x0 + w0].mean())
            for name, oy, w, h in offsets[1:]:
                part = big[oy:oy + h, 0:w].astype(np.float32)
                pg = 0.299 * part[..., 0] + 0.587 * part[..., 1] + 0.114 * part[..., 2]
                redge[name][i] = float(np.abs(np.diff(pg, axis=1)).mean() + np.abs(np.diff(pg, axis=0)).mean())
                R, G, B = part[..., 0], part[..., 1], part[..., 2]
                rred[name][i] = float(np.mean((R > 140) & (G < 90) & (B < 90) & (R > 1.8 * G)))
                if name in prev_parts:
                    rdiff[name][i] = max(0.0, float(np.abs(pg - prev_parts[name]).mean()) - 0.8 * g)
                prev_parts[name] = pg
            prev_gray, prev_hist = gray, hist
            i += 1
            if progress and i % 40 == 0:
                progress(0.1 + 0.9 * min(0.99, i / n), "Analisando imagem")
    finally:
        if proc.stdout:
            proc.stdout.close()
        proc.kill()
        proc.wait()
    if i == 0:
        raise media.MediaError("Não foi possível decodificar o vídeo para análise. "
                               + err.text()[-400:].strip())
    if i < n:
        for arr in [motion, scene, luma, sat, sharp, edge_g, black_pt, white_pt,
                    *rdiff.values(), *redge.values(), *rred.values()]:
            arr[i:] = arr[i - 1]
    if progress:
        progress(1.0, "Análise concluída")
    meta["black_point"] = float(np.median(black_pt[:i]))
    meta["white_point"] = float(np.median(white_pt[:i]))
    return Analysis(HOP, duration, _fit(loud, n, -90), _fit(trans, n), motion, scene, luma, sat,
                    sharp, edge_g, rdiff, redge, rred, meta)


# ---------------------------------------------------------------------------
# Eventos: abates, tempo morto
# ---------------------------------------------------------------------------

def _onsets(rise: np.ndarray, thr: float, debounce: int) -> list[int]:
    cand = np.where(rise > thr)[0]
    out: list[int] = []
    for i in cand:
        if out and i - out[-1] < debounce:
            if rise[i] > rise[out[-1]]:
                out[-1] = int(i)
            continue
        out.append(int(i))
    return out


def _step(x: np.ndarray) -> np.ndarray:
    """Subida "nova" em 1 amostra (ou 2, para entradas com fade-in)."""
    if x.size < 3:
        return np.zeros_like(x)
    d1 = np.diff(x, prepend=x[0])
    d2 = x - np.concatenate([x[:2], x[:-2]])
    return np.maximum(d1, 0.7 * d2)


def _threshold(x: np.ndarray, k: float, floor: float) -> float:
    med = float(np.median(x))
    mad = float(np.median(np.abs(x - med))) + 1e-6
    return max(med + k * mad, floor)


def kill_events(a: Analysis, profile: Profile) -> list[dict]:
    """Instantes em que uma entrada nova aparece no kill feed / banner.

    Usa o DEGRAU de subida da densidade de bordas (texto e ícones novos),
    descontando mudanças da tela toda (flicks). Entrada sumindo = descida,
    ignorada. No CS2, degrau de vermelho = abate seu (contorno vermelho).
    """
    events: list[dict] = []
    debounce = max(2, int(round(0.6 / a.hop)))
    g_step = np.abs(np.diff(a.edge_global, prepend=a.edge_global[:1]))
    for r in profile.regions:
        if r.role not in ("killfeed", "banner"):
            continue
        key = f"{profile.key}.{r.name}"
        if key not in a.region_edge:
            continue
        step = _step(median3(a.region_edge[key])) - 0.6 * g_step
        thr = _threshold(step, 8, 0.5)
        idx = _onsets(step, thr, debounce)
        red_step = None
        if profile.own_kill_red and key in a.region_red:
            red_step = _step(a.region_red[key])
            rthr = _threshold(red_step, 10, 0.004)
            # Abate seu com o feed cheio (pouca mudança de bordas) entra pelo vermelho.
            for j in _onsets(red_step, rthr, debounce):
                if all(abs(j - i) > 2 for i in idx):
                    idx.append(j)
            idx.sort()
        for i in idx:
            own = False
            if red_step is not None:
                lo, hi = max(0, i - 1), min(len(red_step), i + 2)
                own = bool(red_step[lo:hi].max() > _threshold(red_step, 10, 0.004))
            strength = float(min(1.0, max(step[i], 0) / (thr * 2.5)))
            events.append({"t": round(i * a.hop, 2), "strength": round(max(0.3, strength), 3),
                           "own": own, "source": r.name})
    events.sort(key=lambda e: e["t"])
    merged: list[dict] = []
    for ev in events:  # o mesmo abate visto em duas regiões
        if merged and ev["t"] - merged[-1]["t"] < 0.6:
            merged[-1]["own"] = merged[-1]["own"] or ev["own"]
            merged[-1]["strength"] = max(merged[-1]["strength"], ev["strength"])
            continue
        merged.append(dict(ev))
    return merged


def grey_mask(a: Analysis, profile: Profile) -> np.ndarray:
    if profile.death_grey <= 0 or a.n < 8:
        return np.zeros(a.n)
    base = float(np.median(a.sat))
    grey = np.clip((base * 0.55 - a.sat) / (base * 0.55 + 1e-6), 0, 1)
    return smooth(grey, 1.0, a.hop)


def dead_mask(a: Analysis, profile: Profile) -> np.ndarray:
    """Trechos parados: pouco som E pouco movimento por >= 1,5 s (ou tela cinza)."""
    loud = a.loudness.copy()
    loud[loud < -80] = -80
    ln = smooth(norm01(loud, 20, 97), 1.0, a.hop)
    mn = smooth(norm01(a.motion, 20, 97), 1.0, a.hop)
    tn = smooth(norm01(a.transient, 50, 99), 1.0, a.hop)
    quiet = (ln < 0.18) & (mn < 0.18) & (tn < 0.2)
    quiet |= grey_mask(a, profile) > 0.5
    out = np.zeros(a.n, dtype=bool)
    run_min = max(1, int(round(1.5 / a.hop)))
    i = 0
    while i < a.n:
        if quiet[i]:
            j = i
            while j < a.n and quiet[j]:
                j += 1
            if j - i >= run_min:
                out[i:j] = True
            i = j
        else:
            i += 1
    return out


def ranges(mask: np.ndarray, hop: float) -> list[list[float]]:
    out, i, n = [], 0, len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j < n and mask[j]:
                j += 1
            out.append([round(i * hop, 2), round(j * hop, 2)])
            i = j
        else:
            i += 1
    return out


# ---------------------------------------------------------------------------
# Score por modo
# ---------------------------------------------------------------------------

def hud_signal(a: Analysis, profile: Profile) -> np.ndarray:
    total = np.zeros(a.n)
    wsum = 0.0
    for r in profile.regions:
        key = f"{profile.key}.{r.name}"
        if key not in a.region_diff:
            continue
        total += r.weight * norm01(a.region_diff[key], 60, 99.5)
        wsum += r.weight
    return total / wsum if wsum else total


def kill_signal(a: Analysis, kills: list[dict], profile: Profile) -> np.ndarray:
    sig = np.zeros(a.n)
    if not kills:
        return sig
    any_own = any(k["own"] for k in kills)
    sigma = 0.5 / a.hop
    span = int(3 * sigma)
    xs = np.arange(-span, span + 1)
    bump = np.exp(-0.5 * (xs / sigma) ** 2)
    for k in kills:
        w = k["strength"]
        if profile.own_kill_red and any_own:
            w *= 1.0 if k["own"] else 0.3
        i = a.idx(k["t"])
        lo, hi = max(0, i - span), min(a.n, i + span + 1)
        sig[lo:hi] += w * bump[lo - (i - span): hi - (i - span)]
    return np.clip(sig, 0, 1)


def score(a: Analysis, profile: Profile, kills: list[dict] | None = None
          ) -> tuple[np.ndarray, dict[str, np.ndarray]]:
    """Curva de intensidade 0..1, relativa ao contexto (evento vs. entorno)."""
    loud = a.loudness.copy()
    if loud.size:
        loud[loud < -80] = np.median(loud)
    parts = {
        "loudness": norm01(loud, 40, 99),
        "transient": norm01(a.transient, 60, 99.5),
        "motion": norm01(a.motion, 40, 99),
        "scene": norm01(a.scene, 90, 99.9),
    }
    if profile.regions:
        parts["hud"] = hud_signal(a, profile)
        parts["kill"] = kill_signal(a, kills if kills is not None else kill_events(a, profile), profile)
    raw = np.zeros(a.n)
    wsum = 0.0
    for k, w in profile.weights.items():
        if w and k in parts:
            raw += w * parts[k]
            wsum += w
    if wsum:
        raw /= wsum
    # Contraste local: o que se destaca do entorno (~30 s) vale mais.
    base = rolling_median(raw, int(30 / a.hop))
    local = np.clip(raw - 0.8 * base, 0, None)
    total = 0.6 * (local / (local.max() + 1e-9)) + 0.4 * (raw / (raw.max() + 1e-9))
    grey = grey_mask(a, profile)
    if grey.any():
        parts["death"] = grey
        total = total * (1 - profile.death_grey * np.clip(grey * 2, 0, 1))
    total = smooth(total, profile.smooth_seconds, a.hop)
    if total.size and total.max() > 0:
        total = total / total.max()
    return total, parts


def color_stats(a: Analysis) -> dict[str, float]:
    """Brilho médio, pontos de preto/branco (medianos por quadro) e saturação."""
    if not a.n:
        return {"luma_mean": 0.4, "black": 0.02, "white": 0.95, "sat_mean": 0.3}
    return {
        "luma_mean": float(np.mean(a.luma)),
        "black": float(a.meta.get("black_point", 0.02)),
        "white": float(a.meta.get("white_point", 0.95)),
        "sat_mean": float(np.mean(a.sat)),
    }


# ---------------------------------------------------------------------------
# Faixas de áudio
# ---------------------------------------------------------------------------

def inspect_tracks(path: str | Path, info: dict, seconds: float = 600.0) -> list[dict]:
    """Para cada faixa: canal mudo (mic só na esquerda) e se já está contida na faixa 1.

    No OBS é comum a faixa 1 ser a mistura (jogo + mic) e a faixa 2 só o mic;
    usar as duas dobraria a voz. Correlação alta com a faixa 1 => desligar.
    """
    tracks = info.get("audio_tracks") or []
    out: list[dict] = []
    if not tracks:
        return out
    dur = min(seconds, float(info.get("duration") or seconds))
    sr = 8000
    data = []
    for t in tracks:
        try:
            st = media.read_audio(path, sr, track=t["index"], channels=2, duration=dur)
        except media.MediaError:
            st = np.zeros((0, 2), dtype=np.float32)
        data.append(st)
    base = data[0].mean(axis=1) if data[0].size else np.zeros(0)
    for t, st in zip(tracks, data):
        chk = channel_check(st)
        mono = st.mean(axis=1) if st.size else np.zeros(0)
        if chk["mono_fix"] == "left":
            mono = st[:, 0]
        elif chk["mono_fix"] == "right":
            mono = st[:, 1]
        rms = float(np.sqrt(np.mean(mono.astype(np.float64) ** 2))) if mono.size else 0.0
        corr = 0.0
        if t["index"] > 0 and mono.size and base.size:
            n = min(mono.size, base.size)
            x, y = mono[:n].astype(np.float64), base[:n].astype(np.float64)
            active = np.abs(x) > max(1e-4, float(np.median(np.abs(x))))
            if active.sum() > sr:
                x, y = x[active], y[active]
                den = math.sqrt(float((x * x).sum() * (y * y).sum())) + 1e-12
                corr = float((x * y).sum() / den)
        silent = rms < 1e-4
        if t["index"] == 0:
            role = "game"
        elif silent or corr > 0.25:
            role = "off"
        elif t["index"] == 1:
            role = "voice"
        else:
            role = "off"
        out.append({"index": t["index"], "mono_fix": chk["mono_fix"], "corr_with_1": round(corr, 3),
                    "silent": silent, "role": role})
    return out
