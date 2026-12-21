"""Pré-edição automática: transforma a análise num projeto editável.

Resultado (dicionário JSON):
  timeline  clipes do vídeo longo (YouTube), na ordem de saída
  shorts    cortes verticais para TikTok / Reels / Shorts
  color     correção de cor (automática + look do modo)
  audio     tratamento de áudio
Tudo isso é só um ponto de partida: a interface permite mudar qualquer valor.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field

import numpy as np

from .analysis import Analysis, color_stats, score as compute_score
from .profiles import PLATFORMS, SHORT_PLATFORMS, Profile, get_profile


def _id() -> str:
    return uuid.uuid4().hex[:8]


@dataclass
class Moment:
    start: float
    end: float
    peaks: list[tuple[float, float]] = field(default_factory=list)  # (tempo, valor)

    @property
    def length(self) -> float:
        return self.end - self.start

    @property
    def score(self) -> float:
        vals = sorted((v for _, v in self.peaks), reverse=True)
        if not vals:
            return 0.0
        # Vários picos juntos (multi-kill / luta longa) valem mais.
        return vals[0] + 0.35 * sum(vals[1:])

    @property
    def main_peak(self) -> float:
        return max(self.peaks, key=lambda p: p[1])[0] if self.peaks else (self.start + self.end) / 2


# ---------------------------------------------------------------------------
# Picos e momentos
# ---------------------------------------------------------------------------

def find_peaks(curve: np.ndarray, hop: float, percentile: float, min_gap: float,
               floor: float = 0.2) -> list[tuple[float, float]]:
    if curve.size == 0:
        return []
    thr = max(floor, float(np.percentile(curve, percentile)))
    gap = max(1, int(round(min_gap / hop)))
    # Máximos locais acima do limiar.
    left = np.concatenate([[-np.inf], curve[:-1]])
    right = np.concatenate([curve[1:], [-np.inf]])
    cand = np.where((curve >= left) & (curve >= right) & (curve >= thr))[0]
    order = cand[np.argsort(-curve[cand])]
    taken: list[int] = []
    for i in order:
        if all(abs(i - j) >= gap for j in taken):
            taken.append(int(i))
    taken.sort()
    return [(i * hop, float(curve[i])) for i in taken]


def build_moments(peaks: list[tuple[float, float]], profile: Profile, duration: float) -> list[Moment]:
    moments: list[Moment] = []
    for t, v in peaks:
        m = Moment(max(0.0, t - profile.pre_roll), min(duration, t + profile.post_roll), [(t, v)])
        if moments and m.start - moments[-1].end <= profile.merge_gap:
            last = moments[-1]
            last.end = max(last.end, m.end)
            last.peaks.append((t, v))
        else:
            moments.append(m)
    out: list[Moment] = []
    for m in moments:
        if m.length > profile.max_clip:
            m = trim_moment(m, profile.max_clip, profile, duration)
        if m.length < profile.min_clip:
            pad = (profile.min_clip - m.length) / 2
            m.start, m.end = max(0.0, m.start - pad), min(duration, m.end + pad)
        out.append(m)
    return out


def trim_moment(m: Moment, length: float, profile: Profile, duration: float) -> Moment:
    """Reduz um momento a `length` segundos mantendo os picos mais fortes."""
    if m.length <= length:
        return m
    best_start, best_val = m.start, -1.0
    # Janela deslizante que maximiza a soma dos picos (e respeita o pré-roll).
    starts = sorted({max(m.start, min(m.end - length, t - min(profile.pre_roll, length * 0.6)))
                     for t, _ in m.peaks})
    for s in starts:
        val = sum(v for t, v in m.peaks if s <= t <= s + length)
        if val > best_val:
            best_start, best_val = s, val
    s = best_start
    peaks = [(t, v) for t, v in m.peaks if s <= t <= s + length]
    return Moment(s, min(duration, s + length), peaks or m.peaks[:1])


def detect_moments(curve: np.ndarray, a: Analysis, profile: Profile, percentile: float) -> list[Moment]:
    peaks = find_peaks(curve, a.hop, percentile, profile.min_peak_gap)
    return build_moments(peaks, profile, a.duration)


# ---------------------------------------------------------------------------
# Seleção para o tempo-alvo
# ---------------------------------------------------------------------------

def _merge(moments: list[Moment], gap: float) -> list[Moment]:
    moments = sorted(moments, key=lambda m: m.start)
    out: list[Moment] = []
    for m in moments:
        if out and m.start <= out[-1].end + gap:
            out[-1].end = max(out[-1].end, m.end)
            out[-1].peaks += m.peaks
        else:
            out.append(Moment(m.start, m.end, list(m.peaks)))
    return out


def select_for_duration(moments: list[Moment], target: float, profile: Profile,
                        duration: float) -> list[Moment]:
    chosen: list[Moment] = []
    remaining = target
    for m in sorted(moments, key=lambda m: m.score, reverse=True):
        if remaining < profile.min_clip * 0.8:
            break
        if m.length <= remaining:
            chosen.append(m)
            remaining -= m.length
        elif remaining >= profile.min_clip:
            t = trim_moment(m, remaining, profile, duration)
            chosen.append(t)
            remaining -= t.length
    return sorted(chosen, key=lambda m: m.start)


def expand_to_fill(moments: list[Moment], target: float, profile: Profile,
                   duration: float) -> list[Moment]:
    """Quando faltam destaques, dá mais contexto aos clipes até chegar no alvo."""
    for _ in range(60):
        total = sum(m.length for m in moments)
        deficit = target - total
        if deficit <= 0.25 or not moments:
            break
        delta = deficit / len(moments)
        for m in moments:
            m.start = max(0.0, m.start - delta * 0.6)
            m.end = min(duration, m.end + delta * 0.4)
        moments = _merge(moments, 0.05)
        if len(moments) == 1 and moments[0].start <= 0 and moments[0].end >= duration:
            break
    # Ajuste fino se passou do alvo.
    total = sum(m.length for m in moments)
    if total > target and moments:
        excess = total - target
        weakest = min(moments, key=lambda m: m.score)
        weakest.end = max(weakest.start + 1.0, weakest.end - excess)
    return moments


# ---------------------------------------------------------------------------
# Clipes / efeitos
# ---------------------------------------------------------------------------

def make_clip(start: float, end: float, *, label: str = "", score: float = 0.0,
              kind: str = "highlight", speed: float = 1.0, zoom: float = 1.0,
              group: str | None = None) -> dict:
    return {
        "id": _id(),
        "start": round(float(start), 3),
        "end": round(float(end), 3),
        "speed": round(float(speed), 3),
        "zoom": round(float(zoom), 3),
        "enabled": True,
        "label": label,
        "score": round(float(score), 3),
        "kind": kind,
        "group": group or _id(),
    }


def clip_out_length(c: dict) -> float:
    return max(0.0, (c["end"] - c["start"]) / max(0.05, c.get("speed", 1.0)))


def timeline_length(clips: list[dict]) -> float:
    return sum(clip_out_length(c) for c in clips if c.get("enabled", True))


def apply_effects(clip: dict, peak_t: float, profile: Profile) -> list[dict]:
    """Divide o clipe em [antes][pico em câmera lenta + zoom][depois]."""
    if profile.slowmo_speed >= 1.0 and profile.punch_zoom <= 1.0:
        return [clip]
    seg = profile.slowmo_seconds or 1.0
    s0 = max(clip["start"], peak_t - 0.2)
    s1 = min(clip["end"], s0 + seg)
    if s1 - s0 < 0.3:
        return [clip]
    out = []
    g = clip["group"]
    if s0 - clip["start"] >= 0.1:
        out.append(make_clip(clip["start"], s0, label=clip["label"], score=clip["score"],
                             kind=clip["kind"], group=g))
    out.append(make_clip(s0, s1, label=clip["label"] + " ⚡", score=clip["score"], kind=clip["kind"],
                         speed=min(1.0, profile.slowmo_speed), zoom=max(1.0, profile.punch_zoom), group=g))
    if clip["end"] - s1 >= 0.1:
        out.append(make_clip(s1, clip["end"], label=clip["label"], score=clip["score"],
                             kind=clip["kind"], group=g))
    return out


def moments_to_clips(moments: list[Moment], profile: Profile, effects: bool,
                     label_prefix: str = "Destaque") -> list[dict]:
    clips: list[dict] = []
    all_peaks = sorted((v for m in moments for _, v in m.peaks), reverse=True)
    cut = all_peaks[max(0, int(math.ceil(len(all_peaks) * profile.effects_top_fraction)) - 1)] if all_peaks else 2
    for i, m in enumerate(moments, 1):
        base = make_clip(m.start, m.end, label=f"{label_prefix} {i}", score=m.score)
        best_t, best_v = max(m.peaks, key=lambda p: p[1]) if m.peaks else (m.start, 0)
        if effects and best_v >= cut and m.start <= best_t <= m.end:
            clips += apply_effects(base, best_t, profile)
        else:
            clips.append(base)
    return clips


# ---------------------------------------------------------------------------
# Cor e áudio
# ---------------------------------------------------------------------------

def auto_color(a: Analysis) -> dict[str, float]:
    st = color_stats(a)
    mean, rng, sat = st["luma_mean"], st["luma_p95"] - st["luma_p05"], st["sat_mean"]
    return {
        "brightness": round(float(np.clip((0.30 - mean) * 0.25, 0, 0.06)), 3),
        "gamma": round(float(np.clip(1 + (0.40 - mean) * 1.1, 0.85, 1.35)), 3),
        "contrast": round(float(np.clip(1 + (0.55 - rng) * 0.35, 0.95, 1.2)), 3),
        "saturation": round(float(np.clip(1 + (0.28 - sat) * 1.2, 0.9, 1.3)), 3),
    }


def combine_color(auto: dict, look: dict) -> dict:
    out = dict(look)
    out["brightness"] = round(look.get("brightness", 0) + auto.get("brightness", 0), 3)
    limits = {"gamma": (0.8, 1.4), "contrast": (0.9, 1.3), "saturation": (0.8, 1.5)}
    for k, (lo, hi) in limits.items():
        out[k] = round(float(np.clip(look.get(k, 1.0) * auto.get(k, 1.0), lo, hi)), 3)
    return out


# ---------------------------------------------------------------------------
# Cortes verticais
# ---------------------------------------------------------------------------

def _short_from_moment(m: Moment, plat: dict, profile: Profile, duration: float,
                       curve: np.ndarray, hop: float) -> list[Moment]:
    ideal, lo, hi = plat["ideal_duration"], plat["min_duration"], plat["max_duration"]
    first_peak = min(t for t, _ in m.peaks) if m.peaks else m.start
    # Gancho: começa quase em cima da ação (1º segundo já tem algo acontecendo).
    hook_pre = min(profile.pre_roll, 2.5 if profile.key == "lol" else 1.2)
    start = max(0.0, max(m.start, first_peak - hook_pre))
    last_peak = max(t for t, _ in m.peaks) if m.peaks else m.end
    # Final seco logo após o último pico: favorece o "loop" (rever o vídeo).
    end = min(duration, last_peak + min(profile.post_roll, 1.2))
    if end - start > hi:
        mm = trim_moment(Moment(start, end, m.peaks), ideal, profile, duration)
        start, end = mm.start, mm.end
    if end - start < lo:
        need = lo - (end - start)
        start = max(0.0, start - need * 0.7)
        end = min(duration, end + need * 0.3)
    return [Moment(start, end, [p for p in m.peaks if start <= p[0] <= end] or m.peaks)]


def _compilation(moments: list[Moment], plat: dict, profile: Profile, duration: float) -> list[Moment]:
    ideal = plat["ideal_duration"]
    best = sorted(moments, key=lambda m: m.score, reverse=True)[:6]
    if len(best) < 2:
        return []
    per = max(3.0, ideal / min(len(best), max(2, int(ideal // 5))))
    parts = []
    total = 0.0
    for m in best:
        if total + 2.0 > ideal:
            break
        length = min(per, ideal - total)
        t = m.main_peak
        s = max(0.0, t - length * 0.7)
        e = min(duration, s + length)
        parts.append(Moment(s, e, [(t, max(v for _, v in m.peaks))]))
        total += e - s
    if len(parts) < 2:
        return []
    # Ordem de retenção: o 2º melhor abre (gancho), o melhor fecha (recompensa).
    parts.sort(key=lambda p: p.score, reverse=True)
    return [parts[1]] + parts[2:][::-1] + [parts[0]]


def build_shorts(moments: list[Moment], profile: Profile, a: Analysis, curve: np.ndarray,
                 count: int) -> list[dict]:
    shorts: list[dict] = []
    if not moments or count <= 0:
        return shorts
    ranked = sorted(moments, key=lambda m: m.score, reverse=True)
    for plat_key in SHORT_PLATFORMS:
        plat = PLATFORMS[plat_key]
        n_single = count - 1 if len(ranked) >= 3 and count >= 2 else count
        for i, m in enumerate(ranked[:n_single]):
            parts = _short_from_moment(m, plat, profile, a.duration, curve, a.hop)
            clips = moments_to_clips(parts, profile, effects=True, label_prefix="Corte")
            shorts.append(_short_dict(plat_key, clips, profile, i, f"Melhor momento #{i + 1}"))
        if len(ranked) >= 3 and count >= 2:
            parts = _compilation(ranked, plat, profile, a.duration)
            if parts:
                clips = moments_to_clips(parts, profile, effects=False, label_prefix="Parte")
                # Câmera lenta só no clímax (último trecho).
                head, tail = clips[:-1], apply_effects(clips[-1], parts[-1].main_peak, profile)
                shorts.append(_short_dict(plat_key, head + tail, profile, n_single, "Compilado dos melhores"))
    return shorts


def _short_dict(platform: str, clips: list[dict], profile: Profile, i: int, name: str) -> dict:
    hooks = profile.hook_texts or [""]
    return {
        "id": _id(),
        "platform": platform,
        "name": name,
        "clips": clips,
        "layout": profile.vertical_layout,   # crop | blur
        "crop_x": 0.5,                       # centro do recorte vertical (0..1)
        "crop_zoom": profile.vertical_crop_zoom,
        "hook_text": hooks[i % len(hooks)],
        "hook_seconds": 2.5,
        "enabled": True,
    }


# ---------------------------------------------------------------------------
# Projeto
# ---------------------------------------------------------------------------

def auto_edit(a: Analysis, mode: str, target_duration: float, shorts_count: int = 3,
              teaser: bool = True, effects: bool = True) -> dict:
    profile = get_profile(mode)
    curve, parts = compute_score(a, profile)
    target = max(5.0, min(float(target_duration), a.duration))

    if target >= a.duration - 0.5:
        # Pediu o vídeo inteiro: só tratamento de imagem/áudio.
        timeline = [make_clip(0, a.duration, label="Vídeo completo", score=1.0, kind="full")]
        moments = detect_moments(curve, a, profile, profile.peak_percentile)
    else:
        moments = detect_moments(curve, a, profile, profile.peak_percentile)
        pct = profile.peak_percentile
        while sum(m.length for m in moments) < target and pct > 40:
            pct -= 10
            moments = detect_moments(curve, a, profile, pct)

        use_teaser = teaser and target >= 45 and moments
        budget = target
        timeline = []
        for _ in range(5):
            teaser_clip = []
            b = budget
            if use_teaser:
                best = max(moments, key=lambda m: max(v for _, v in m.peaks))
                t = max(best.peaks, key=lambda p: p[1])[0]
                ts = max(0.0, t - profile.teaser_seconds * 0.65)
                te = min(a.duration, ts + profile.teaser_seconds)
                teaser_clip = [make_clip(ts, te, label="Abertura (gancho)", score=1.0, kind="teaser")]
                b -= te - ts
            chosen = select_for_duration(moments, b, profile, a.duration)
            chosen = expand_to_fill(chosen, b, profile, a.duration)
            timeline = teaser_clip + moments_to_clips(chosen, profile, effects)
            over = timeline_length(timeline) - target
            if over <= 0.5:
                break
            budget -= over

    auto = auto_color(a)
    events = sorted(
        ({"t": round(t, 2), "v": round(v, 3)} for m in detect_moments(curve, a, profile, profile.peak_percentile)
         for t, v in m.peaks),
        key=lambda e: e["t"])
    return {
        "mode": mode,
        "mode_label": profile.label,
        "target_duration": round(target, 2),
        "timeline": timeline,
        "shorts": build_shorts(moments, profile, a, curve, shorts_count),
        "color": combine_color(auto, profile.color),
        "color_auto": auto,
        "color_look": profile.color,
        "audio": dict(profile.audio),
        "curve": {"hop": a.hop, "values": [round(float(x), 3) for x in curve]},
        "events": events,
        "export": {"resolution": 1080, "fps": 0, "quality": "alta"},
    }
