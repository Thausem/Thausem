"""Pré-edição automática: transforma a análise num projeto editável.

Fluxo:
  eventos (picos da curva + abates + marcadores) -> sequências (round/luta)
  -> partes (contexto antes/depois, trechos parados acelerados, cortes secos
  entre abates distantes) -> refinamento das bordas (sem tempo morto, corte no
  vale do áudio) -> seleção até a duração escolhida -> ordem (cronológica com
  abertura de gancho, ou crescendo) -> efeitos nos melhores lances.
Também monta os cortes verticais por plataforma e a cor/áudio iniciais.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field, replace

import numpy as np

from .analysis import Analysis, color_stats, dead_mask, kill_events, ranges, score as compute_score
from .profiles import SHORT_PLATFORMS, Format, Profile, get_profile, short_rule
from .retime import timeline_length
from .transitions import JOIN_DEFAULT, JOIN_STYLES, apply_joins, joins_of


def _id() -> str:
    return uuid.uuid4().hex[:8]


# ---------------------------------------------------------------------------
# Estruturas
# ---------------------------------------------------------------------------

@dataclass
class Event:
    t: float
    v: float
    kill: bool = False
    own: bool = False
    forced: bool = False


@dataclass
class Part:
    start: float
    end: float
    speed: float = 1.0

    @property
    def out_len(self) -> float:
        return max(0.0, (self.end - self.start) / self.speed)


@dataclass
class Seq:
    events: list[Event]
    parts: list[Part] = field(default_factory=list)
    label: str = ""
    kills: int = 0

    @property
    def start(self) -> float:
        return self.parts[0].start if self.parts else self.events[0].t

    @property
    def end(self) -> float:
        return self.parts[-1].end if self.parts else self.events[-1].t

    @property
    def length(self) -> float:
        return sum(p.out_len for p in self.parts)

    @property
    def forced(self) -> bool:
        return any(e.forced for e in self.events)

    @property
    def score(self) -> float:
        vals = sorted((e.v for e in self.events), reverse=True)
        if not vals:
            return 0.0
        return vals[0] + 0.5 * sum(vals[1:]) + (10.0 if self.forced else 0.0)

    @property
    def climax(self) -> Event:
        """Lance principal: o último abate de uma sequência (fecha o 3K/ACE) ou o maior pico."""
        kills = [e for e in self.events if e.kill]
        if len(kills) >= 2:
            return kills[-1]
        return max(self.events, key=lambda e: e.v)


@dataclass
class Ctx:
    a: Analysis
    profile: Profile
    curve: np.ndarray
    dead: np.ndarray
    loud: np.ndarray
    scene_thr: float
    own_info: bool


# ---------------------------------------------------------------------------
# Eventos
# ---------------------------------------------------------------------------

def find_peaks(curve: np.ndarray, hop: float, percentile: float, min_gap: float,
               floor: float = 0.2) -> list[tuple[float, float]]:
    if curve.size == 0:
        return []
    thr = max(floor, float(np.percentile(curve, percentile)))
    gap = max(1, int(round(min_gap / hop)))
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


def collect_events(ctx: Ctx, kills: list[dict], percentile: float,
                   markers: list[float]) -> list[Event]:
    a, p = ctx.a, ctx.profile
    evs = [Event(t, v) for t, v in find_peaks(ctx.curve, a.hop, percentile, p.min_peak_gap)]
    for k in kills:
        if ctx.own_info and not k["own"]:
            continue  # abate de companheiro de time: só influencia a curva
        i = a.idx(k["t"])
        near = float(ctx.curve[max(0, i - 2): i + 3].max()) if ctx.curve.size else 0.0
        evs.append(Event(k["t"], max(near, 0.55 + 0.35 * k["strength"]), kill=True, own=k["own"]))
    for t in markers:
        if 0 <= t <= a.duration:
            evs.append(Event(float(t), 1.5, forced=True))
    evs.sort(key=lambda e: e.t)
    merged: list[Event] = []
    for e in evs:
        if merged and e.t - merged[-1].t < min(0.75, p.min_peak_gap):
            m = merged[-1]
            m.v = max(m.v, e.v)
            m.kill, m.own, m.forced = m.kill or e.kill, m.own or e.own, m.forced or e.forced
            if e.kill:
                m.t = e.t
            continue
        merged.append(e)
    return merged


# ---------------------------------------------------------------------------
# Sequências e partes
# ---------------------------------------------------------------------------

def _dead_run_between(ctx: Ctx, t0: float, t1: float, min_len: float) -> bool:
    a = ctx.a
    i0, i1 = a.idx(t0), a.idx(t1)
    run = 0
    need = int(min_len / a.hop)
    for i in range(i0, i1):
        run = run + 1 if ctx.dead[i] else 0
        if run >= need:
            return True
    return False


def _counted(ctx: Ctx, e: Event) -> bool:
    """Abate que conta para o rótulo (2K, 3K...): o seu, quando o feed diz de quem é."""
    return e.kill and (e.own or not ctx.own_info)


def group_events(ctx: Ctx, events: list[Event], pre: float, post: float) -> list[Seq]:
    p = ctx.profile
    seqs: list[Seq] = []
    for e in events:
        if seqs:
            cur = seqs[-1]
            gap = e.t - cur.events[-1].t
            near = gap <= pre + post + p.merge_gap
            last_kill = next((x for x in reversed(cur.events) if x.kill), None)
            chain = (e.kill and last_kill is not None and e.t - last_kill.t <= p.chain_gap
                     and not _dead_run_between(ctx, last_kill.t, e.t, p.chain_break))
            # CS2: no máximo 5 abates seus por round (5 contra 5); o 6º é de outro round.
            full = (p.round_kills > 0 and _counted(ctx, e)
                    and sum(_counted(ctx, x) for x in cur.events) >= p.round_kills)
            if (near or chain) and not full:
                seqs[-1].events.append(e)
                continue
        seqs.append(Seq([e]))
    return seqs


def build_parts(events: list[Event], pre: float, post: float, cont_gap: float, jump_gap: float,
                gap_speed: float, duration: float) -> list[Part]:
    wins = [(max(0.0, e.t - pre), min(duration, e.t + post)) for e in events]
    parts = [Part(*wins[0])]
    for s, e in wins[1:]:
        last = parts[-1]
        gap = s - last.end
        if gap <= cont_gap:
            last.end = max(last.end, e)
        elif gap <= jump_gap:
            if gap_speed > 1.0:
                parts.append(Part(last.end, s, gap_speed))  # trecho entre lances acelerado
                parts.append(Part(s, e))
            else:
                last.end = max(last.end, e)
        else:
            parts.append(Part(s, e))  # corte seco
    return [pp for pp in parts if pp.end - pp.start > 0.05]


def label_seq(seq: Seq, ctx: Ctx) -> None:
    p = ctx.profile
    n = sum(_counted(ctx, e) for e in seq.events)
    seq.kills = n
    if p.key == "cs2":
        seq.label = {0: "Lance", 1: "Abate", 2: "2K", 3: "3K", 4: "4K"}.get(n, "ACE")
    elif p.key == "lol":
        seq.label = f"Teamfight ({n} abates)" if n >= 3 else ("2 abates" if n == 2 else ("Abate" if n == 1 else "Jogada"))
    else:
        seq.label = "Destaque"
    if seq.forced:
        seq.label = "Marcado: " + seq.label


def make_seqs(ctx: Ctx, events: list[Event], fmt: Format, allow_retime: bool) -> list[Seq]:
    p = ctx.profile
    pre, post = p.pre_roll * fmt.context, p.post_roll * fmt.context
    max_clip = fmt.max_clip or p.max_clip
    seqs = group_events(ctx, events, pre, post)
    out = []
    for s in seqs:
        s.parts = build_parts(s.events, pre, post, p.continuous_gap * fmt.context, p.jump_cut_gap * fmt.context,
                              p.gap_speed if allow_retime else 1.0, ctx.a.duration)
        if s.length > max_clip:
            s = shrink_seq(ctx, s, max_clip, allow_retime)
        refine_seq(ctx, s, pre)
        label_seq(s, ctx)
        if s.length >= 0.5:
            out.append(s)
    return out


def shrink_seq(ctx: Ctx, s: Seq, length: float, allow_retime: bool) -> Seq:
    """Reduz uma sequência a `length` segundos de saída mantendo os melhores lances."""
    p = ctx.profile
    dur = ctx.a.duration
    pre, post = max(1.0, p.pre_roll * 0.5), max(0.6, p.post_roll * 0.5)
    speed = p.gap_speed if allow_retime else 1.0

    def parts_for(evs: list[Event]) -> list[Part]:
        return build_parts(evs, pre, post, p.continuous_gap * 0.5, p.continuous_gap, speed, dur)

    parts = parts_for(s.events)
    if sum(x.out_len for x in parts) <= length:
        return Seq(s.events, parts)
    # Janela contígua de eventos com maior valor que cabe.
    best, best_val = None, -1.0
    evs = s.events
    for i in range(len(evs)):
        for j in range(i, len(evs)):
            sub = evs[i: j + 1]
            ps = parts_for(sub)
            if sum(x.out_len for x in ps) > length:
                break
            val = sum(e.v for e in sub) + (5 if sub[-1] is s.climax else 0)
            if val > best_val:
                best, best_val = (sub, ps), val
    if best is None:
        c = s.climax
        a0 = max(0.0, c.t - length * 0.65)
        return Seq([c], [Part(a0, min(dur, a0 + length))])
    return Seq(best[0], best[1])


def refine_seq(ctx: Ctx, s: Seq, pre: float) -> None:
    """Bordas sem tempo morto e no vale do áudio (não corta no meio de um som)."""
    a = ctx.a
    hop = a.hop
    for k, part in enumerate(s.parts):
        if part.speed != 1.0:
            continue
        evs_in = [e.t for e in s.events if part.start - 0.01 <= e.t <= part.end + 0.01]
        if not evs_in:
            continue
        lim_s = min(evs_in) - min(1.0, pre * 0.4)
        lim_e = max(evs_in) + 0.5
        st, en = part.start, part.end
        prev_contig = k > 0 and abs(s.parts[k - 1].end - st) < 1e-6
        next_contig = k + 1 < len(s.parts) and abs(s.parts[k + 1].start - en) < 1e-6
        if not prev_contig:
            while st + hop <= lim_s and ctx.dead[a.idx(st)] and ctx.dead[a.idx(st + hop)]:
                st += hop
            st = _valley(ctx, max(0.0, st - 0.3), min(st + 0.3, lim_s), st)
            st = _scene_snap(ctx, st, lim_s)
        if not next_contig:
            while en - hop >= lim_e and ctx.dead[a.idx(en - hop)]:
                en -= hop
            en = _valley(ctx, max(en - 0.3, lim_e), min(a.duration, en + 0.3), en)
        if en - st >= 0.5:
            part.start, part.end = round(st, 3), round(en, 3)


def _valley(ctx: Ctx, lo: float, hi: float, default: float) -> float:
    if hi <= lo:
        return default
    a = ctx.a
    i0, i1 = a.idx(lo), a.idx(hi)
    if i1 <= i0:
        return default
    seg = ctx.loud[i0: i1 + 1]
    j = int(np.argmin(seg))
    if seg[j] < ctx.loud[a.idx(default)] - 1.5:  # só muda se for de fato mais baixo
        return (i0 + j) * a.hop
    return default


def _scene_snap(ctx: Ctx, t: float, limit: float) -> float:
    a = ctx.a
    i0, i1 = a.idx(t - 0.5), a.idx(min(t + 0.5, limit))
    if i1 <= i0:
        return t
    seg = a.scene[i0: i1 + 1]
    j = int(np.argmax(seg))
    if seg[j] >= ctx.scene_thr:
        return (i0 + j) * a.hop
    return t


# ---------------------------------------------------------------------------
# Seleção para a duração
# ---------------------------------------------------------------------------

def seq_length(seqs: list[Seq]) -> float:
    return sum(s.length for s in seqs)


def select_for_duration(ctx: Ctx, seqs: list[Seq], budget: float, allow_retime: bool) -> list[Seq]:
    p = ctx.profile
    chosen: list[Seq] = []
    rem = budget
    for s in sorted(seqs, key=lambda x: (not x.forced, -x.score)):
        if rem < p.min_clip * 0.8:
            break
        if any(s.start < c.end and c.start < s.end for c in chosen):
            continue
        if s.length <= rem:
            chosen.append(s)
            rem -= s.length
        elif rem >= p.min_clip:
            t = shrink_seq(ctx, s, rem, allow_retime)
            t.label, t.kills = s.label, s.kills
            chosen.append(t)
            rem -= t.length
    return sorted(chosen, key=lambda x: x.start)


def expand_to_fill(ctx: Ctx, seqs: list[Seq], target: float) -> list[Seq]:
    """Sem destaques suficientes: dá mais contexto aos trechos (60% antes, 40% depois)."""
    dur = ctx.a.duration
    for _ in range(80):
        deficit = target - seq_length(seqs)
        if deficit <= 0.25 or not seqs:
            break
        delta = deficit / len(seqs)
        for s in seqs:
            s.parts[0].start = max(0.0, s.parts[0].start - delta * 0.6)
            s.parts[-1].end = min(dur, s.parts[-1].end + delta * 0.4)
        seqs = _merge_overlaps(seqs)
        if len(seqs) == 1 and seqs[0].start <= 0 and seqs[0].end >= dur:
            break
    deficit = target - seq_length(seqs)
    if deficit > 0.25 and seqs:
        _fill_inner(ctx, seqs, deficit)
    return seqs


def _fill_inner(ctx: Ctx, seqs: list[Seq], deficit: float) -> None:
    """Bordas já no limite (pedido perto da duração do vídeo): devolve à
    velocidade normal os trechos acelerados e depois fecha cortes secos,
    os menores e com menos tempo morto primeiro, até cobrir o que falta."""
    for s in seqs:
        for part in s.parts:
            if deficit <= 0.1:
                return
            if part.speed > 1.0:
                full = part.end - part.start
                gain = full - part.out_len
                if gain <= deficit:
                    part.speed = 1.0
                    deficit -= gain
                else:
                    part.speed = round(max(1.0, full / (part.out_len + deficit)), 4)
                    return
    a = ctx.a
    gaps: list[tuple[float, float, Part, Part]] = []
    flat = [(s, part) for s in seqs for part in s.parts]
    for (_s0, p0), (_s1, p1) in zip(flat, flat[1:]):
        g = p1.start - p0.end
        if g > 0.05:
            i0, i1 = a.idx(p0.end), max(a.idx(p0.end) + 1, a.idx(p1.start))
            dead = float(np.mean(ctx.dead[i0:i1])) if i1 > i0 else 0.0
            gaps.append((dead, g, p0, p1))
    for dead, g, p0, p1 in sorted(gaps, key=lambda x: (x[0] > 0.5, x[1])):
        if deficit <= 0.1:
            return
        fill = min(g, deficit)
        # metade de cada lado do corte (o corte continua, com mais contexto)
        if p0.speed == 1.0 and p1.speed == 1.0:
            p0.end = round(p0.end + fill / 2, 3)
            p1.start = round(p1.start - fill / 2, 3) if fill < g else p0.end
        elif p0.speed == 1.0:
            p0.end = round(p0.end + fill, 3)
        elif p1.speed == 1.0:
            p1.start = round(p1.start - fill, 3)
        else:
            continue
        deficit -= fill


def _merge_overlaps(seqs: list[Seq]) -> list[Seq]:
    seqs = sorted(seqs, key=lambda s: s.start)
    out: list[Seq] = []
    for s in seqs:
        if out and s.start <= out[-1].end:
            o = out[-1]
            o.events += s.events
            for part in s.parts:
                if part.start < o.parts[-1].end:
                    part.start = o.parts[-1].end
                if part.end - part.start > 0.05:
                    if part.speed == o.parts[-1].speed and abs(part.start - o.parts[-1].end) < 1e-6:
                        o.parts[-1].end = part.end
                    else:
                        o.parts.append(part)
            o.kills += s.kills
            if s.kills > 0 or not o.label:
                o.label = o.label if o.kills > s.kills else s.label
        else:
            out.append(s)
    return out


# ---------------------------------------------------------------------------
# Clipes e efeitos
# ---------------------------------------------------------------------------

def make_clip(start: float, end: float, *, label: str = "", score: float = 0.0, kind: str = "highlight",
              speed: float = 1.0, zoom: float = 1.0, ramp: float = 0.0, zoom_ease: float = 0.0,
              group: str | None = None, kills: int = 0, fx_t: float | None = None) -> dict:
    c = {
        "id": _id(), "start": round(float(start), 3), "end": round(float(end), 3),
        "speed": round(float(speed), 3), "ramp": round(float(ramp), 3),
        "zoom": round(float(zoom), 3), "zoom_ease": round(float(zoom_ease), 3),
        "enabled": True, "label": label, "score": round(float(score), 3), "kind": kind,
        "group": group or _id(), "kills": int(kills),
    }
    if fx_t is not None:
        c["fx_t"] = round(float(fx_t), 3)
    return c


def seq_to_clips(s: Seq, profile: Profile, fx: bool, kind: str = "highlight") -> list[dict]:
    group = _id()
    clips: list[dict] = []
    climax = s.climax
    for part in s.parts:
        common = dict(label=s.label, score=s.score, kind=kind, group=group, kills=s.kills)
        if part.speed != 1.0:
            clips.append(make_clip(part.start, part.end, speed=part.speed, ramp=0.12, **common))
            continue
        inside = part.start + 0.3 <= climax.t <= part.end - 0.2
        if fx and inside and (profile.slowmo_speed < 1.0 or profile.punch_zoom > 1.0):
            s0 = max(part.start, climax.t - 0.25)
            s1 = min(part.end, s0 + max(0.4, profile.slowmo_seconds))
            if s0 - part.start >= 0.1:
                clips.append(make_clip(part.start, s0, **common))
            clips.append(make_clip(s0, s1, speed=min(1.0, profile.slowmo_speed), ramp=profile.ramp,
                                   zoom=max(1.0, profile.punch_zoom), zoom_ease=profile.zoom_ease,
                                   fx_t=climax.t, **common))
            if part.end - s1 >= 0.1:
                clips.append(make_clip(s1, part.end, **common))
        else:
            clips.append(make_clip(part.start, part.end, **common))
    return clips


def order_seqs(seqs: list[Seq], order: str) -> list[Seq]:
    if order != "crescendo" or len(seqs) < 3:
        return sorted(seqs, key=lambda s: s.start)
    ranked = sorted(seqs, key=lambda s: s.score)
    best, second = ranked[-1], ranked[-2]
    rest = ranked[:-2]
    return [second] + rest + [best]


def fx_selection(seqs: list[Seq], fraction: float) -> set[int]:
    if not seqs or fraction <= 0:
        return set()
    n = max(1, int(math.ceil(len(seqs) * fraction)))
    ranked = sorted(range(len(seqs)), key=lambda i: seqs[i].score, reverse=True)
    return set(ranked[:n])


# ---------------------------------------------------------------------------
# Cor e áudio iniciais
# ---------------------------------------------------------------------------

def auto_color(a: Analysis) -> dict[str, float]:
    st = color_stats(a)
    black = round(float(np.clip(st["black"] * 0.85, 0, 0.06)), 3) if st["black"] > 0.03 else 0.0
    white = round(float(np.clip(st["white"] * 1.02, 0.85, 1.0)), 3) if st["white"] < 0.93 else 1.0
    span = max(0.2, white - black)
    mean = (st["luma_mean"] - black) / span
    return {
        "black": black,
        "white": white,
        "gamma": round(float(np.clip(1 + (0.42 - mean) * 1.0, 0.85, 1.3)), 3),
        "saturation": round(float(np.clip(1 + (0.30 - st["sat_mean"]) * 1.0, 0.92, 1.25)), 3),
    }


COLOR_LIMITS = {"gamma": (0.8, 1.4), "contrast": (0.9, 1.3), "saturation": (0.8, 1.5)}


def combine_color(auto: dict, look: dict) -> dict:
    out = dict(look)
    out["black"] = auto.get("black", look.get("black", 0.0))
    out["white"] = auto.get("white", look.get("white", 1.0))
    for k, (lo, hi) in COLOR_LIMITS.items():
        out[k] = round(float(np.clip(look.get(k, 1.0) * auto.get(k, 1.0), lo, hi)), 3)
    return out


def default_tracks(info: dict, track_info: list[dict] | None = None) -> list[dict]:
    """Papel de cada faixa de áudio: jogo, voz ou desligada (ver analysis.inspect_tracks)."""
    found = {t["index"]: t for t in (track_info or [])}
    out = []
    for t in info.get("audio_tracks") or []:
        i = t["index"]
        f = found.get(i, {})
        role = f.get("role") or ("game" if i == 0 else "voice" if i == 1 else "off")
        out.append({"index": i, "role": role, "volume": 1.0, "mono_fix": f.get("mono_fix"),
                    "title": t.get("title") or f"Faixa {i + 1}"})
    return out


# ---------------------------------------------------------------------------
# Cortes verticais
# ---------------------------------------------------------------------------

def speed_up_dead(clips: list[dict], ctx: Ctx, min_len: float = 1.5, speed: float = 1.5) -> list[dict]:
    """Nos cortes curtos, trechos parados (>= 1,5 s) passam acelerados."""
    a = ctx.a
    out: list[dict] = []
    for c in clips:
        if c["speed"] != 1.0 or c["end"] - c["start"] < min_len + 0.5:
            out.append(c)
            continue
        i0, i1 = a.idx(c["start"]), a.idx(c["end"])
        runs, j = [], i0
        while j < i1:
            if ctx.dead[j]:
                k = j
                while k < i1 and ctx.dead[k]:
                    k += 1
                if (k - j) * a.hop >= min_len:
                    runs.append((j * a.hop, k * a.hop))
                j = k
            else:
                j += 1
        if not runs:
            out.append(c)
            continue
        t = c["start"]
        base = {k: c[k] for k in ("label", "score", "kind", "group", "kills")}
        for r0, r1 in runs:
            r0, r1 = max(r0, c["start"]), min(r1, c["end"])
            if r0 - t > 0.05:
                out.append(make_clip(t, r0, **base))
            out.append(make_clip(r0, r1, speed=speed, ramp=0.1, **base))
            t = r1
        if c["end"] - t > 0.05:
            out.append(make_clip(t, c["end"], **base))
    return out


def short_seq(ctx: Ctx, s: Seq, rule: tuple[float, float, float]) -> Seq:
    """Recorta/estende uma sequência para um corte vertical (gancho no 1º segundo)."""
    p = ctx.profile
    lo, hi, ideal = rule
    dur = ctx.a.duration
    pre_in, post = min(p.pre_roll, 2.0), min(p.post_roll, 1.2)
    parts = build_parts(s.events, pre_in, post, p.continuous_gap, p.jump_cut_gap, p.gap_speed, dur)
    parts[0].start = max(0.0, s.events[0].t - p.hook_pre)
    parts[-1].end = min(dur, s.events[-1].t + post)
    ns = Seq(s.events, parts, s.label, s.kills)
    if ns.length > hi:
        ns = shrink_seq(ctx, ns, ideal, True)
        ns.label, ns.kills = s.label, s.kills
    deficit = lo - ns.length
    if 0 < deficit:
        # Contexto: um pouco antes (situação) e o resto depois (reação/final).
        add_pre = min(deficit * 0.4, 3.0)
        ns.parts[0].start = max(0.0, ns.parts[0].start - add_pre)
        ns.parts[-1].end = min(dur, ns.parts[-1].end + (lo - ns.length))
    return ns


def fit_range(clips: list[dict], lo: float, hi: float, duration: float) -> list[dict]:
    """Garante que o corte fique dentro da faixa da plataforma."""
    if not clips:
        return clips
    for _ in range(4):
        L = timeline_length(clips)
        if L < lo - 0.3:
            need = lo - L
            last = clips[-1]
            if abs(last["speed"] - 1.0) < 1e-6 and last["zoom"] <= 1.0:
                last["end"] = round(min(duration, last["end"] + need), 3)
            elif last["end"] + 0.1 < duration:
                base = {k: last[k] for k in ("label", "score", "kind", "group", "kills")}
                clips.append(make_clip(last["end"], min(duration, last["end"] + need), **base))
            if timeline_length(clips) < lo - 0.3:
                first = clips[0]
                if abs(first["speed"] - 1.0) < 1e-6 and first["zoom"] <= 1.0:
                    first["start"] = round(max(0.0, first["start"] - (lo - timeline_length(clips))), 3)
                else:
                    break
        elif L > hi + 0.3:
            excess = L - hi
            first = clips[0]
            if abs(first["speed"] - 1.0) < 1e-6 and first["end"] - first["start"] > excess + 1.0:
                first["start"] = round(first["start"] + excess, 3)
            else:
                last = clips[-1]
                if abs(last["speed"] - 1.0) < 1e-6 and last["end"] - last["start"] > excess + 0.6:
                    last["end"] = round(last["end"] - excess, 3)
                else:
                    break
        else:
            break
    return clips


def _short_dict(platform: str, clips: list[dict], profile: Profile, label: str, name: str,
                cover_t: float, variant: int) -> dict:
    hooks = profile.hooks.get(label) or (profile.hooks.get("fight") if "Teamfight" in label else None) \
        or profile.hooks.get("default") or [""]
    return {
        "id": _id(),
        "platform": platform,
        "name": name,
        "label": label,
        "clips": clips,
        "layout": profile.vertical_layout,     # crop | blur
        "crop_x": 0.5,
        "crop_zoom": 1.0,
        "hook_text": hooks[variant % len(hooks)],
        "hook_seconds": 2.5,
        "captions": [],
        "captions_enabled": True,
        "callouts": profile.callouts,
        "hud": profile.short_hud,
        "loudness": profile.audio.get("short_loudness", -14.0),
        "cover_t": round(cover_t, 2),
        "enabled": True,
    }


def build_shorts(ctx: Ctx, seqs: list[Seq], count: int, tiktok60: bool) -> list[dict]:
    p = ctx.profile
    shorts: list[dict] = []
    if not seqs or count <= 0:
        return shorts
    ranked = sorted(seqs, key=lambda s: s.score, reverse=True)
    plats = list(SHORT_PLATFORMS) + (["tiktok60"] if tiktok60 else [])
    for plat in plats:
        rule = short_rule(p, plat)
        if plat == "tiktok60":
            comp = compilation(ctx, ranked, rule)
            if comp:
                clips, label, cover = comp
                if timeline_length(clips) >= rule[0] - 0.5:
                    shorts.append(_short_dict(plat, clips, p, label, "Compilado 1 min+ (monetizável)", cover, 0))
            continue
        with_comp = len(ranked) >= 3 and count >= 2
        n_single = count - 1 if with_comp else count
        for i, s in enumerate(ranked[:n_single]):
            ns = short_seq(ctx, s, rule)
            if ns.length < rule[0] - 0.5:
                # Lance curto demais: junta o próximo melhor como bônus.
                for extra in ranked:
                    if extra is s or (extra.start < ns.end and ns.start < extra.end):
                        continue
                    es = short_seq(ctx, extra, (0, rule[0] - ns.length + 2, rule[0] - ns.length))
                    ns.parts += es.parts
                    break
            clips = seq_to_clips(ns, p, fx=True)
            clips = fit_range(speed_up_dead(clips, ctx), rule[0], rule[1], ctx.a.duration)
            name = f"{s.label} #{i + 1}" if s.label else f"Melhor momento #{i + 1}"
            shorts.append(_short_dict(plat, clips, p, s.label, name, s.climax.t, i))
        if with_comp:
            comp = compilation(ctx, ranked, rule)
            if comp:
                clips, label, cover = comp
                shorts.append(_short_dict(plat, clips, p, label, "Compilado dos melhores", cover, n_single))
    return shorts


def compilation(ctx: Ctx, ranked: list[Seq], rule: tuple[float, float, float]):
    """2º melhor abre (gancho), os outros no meio, o melhor fecha (em câmera lenta)."""
    p = ctx.profile
    lo, hi, ideal = rule
    dur = ctx.a.duration
    picked: list[Seq] = []
    total = 0.0
    per_max = max(4.0, min(12.0, ideal / 3))
    for s in ranked:
        if any(s.start < q.end and q.start < s.end for q in picked):
            continue
        ns = short_seq(ctx, s, (0, per_max, per_max * 0.8))
        if total + ns.length > hi:
            continue
        picked.append(ns)
        total += ns.length
        if total >= ideal:
            break
    if len(picked) < 2 or total < lo * 0.8:
        return None
    best = max(picked, key=lambda s: s.score)
    second = max((s for s in picked if s is not best), key=lambda s: s.score)
    middle = sorted((s for s in picked if s is not best and s is not second), key=lambda s: s.score)
    order = [second] + middle + [best]
    clips: list[dict] = []
    for s in order:
        clips += seq_to_clips(s, p, fx=(s is best))
    clips = fit_range(speed_up_dead(clips, ctx), lo, hi, dur)
    return clips, best.label, best.climax.t


# ---------------------------------------------------------------------------
# Projeto
# ---------------------------------------------------------------------------

def make_ctx(a: Analysis, profile: Profile, kills: list[dict]) -> Ctx:
    curve, _parts = compute_score(a, profile, kills)
    loud = a.loudness.copy()
    loud[loud < -80] = -80
    scene_thr = max(0.35, float(np.percentile(a.scene, 99.7))) if a.n else 1.0
    own_info = profile.own_kill_red and any(k["own"] for k in kills)
    return Ctx(a, profile, curve, dead_mask(a, profile), loud, scene_thr, own_info)


def auto_edit(a: Analysis, mode: str, target_duration: float, fmt_key: str | None = None,
              shorts_count: int = 3, markers: list[float] | None = None, teaser: bool | None = None,
              effects: bool = True, tiktok60: bool = False, info: dict | None = None,
              prefs: dict | None = None) -> dict:
    """Pré-edição. `prefs` vem do pedido inicial (brief.py):
        pace       multiplica o contexto em volta dos lances (0,6 = mais enxuto, 1,4 = mais respiro)
        order      chrono | crescendo
        min_kills  só lances com pelo menos N abates (teamfights, 3K, ACE...)
        platforms  só estas plataformas nos cortes verticais
    """
    prefs = prefs or {}
    profile = get_profile(mode)
    fmt = profile.get_format(fmt_key)
    kills = kill_events(a, profile) if profile.regions else []
    ctx = make_ctx(a, profile, kills)
    markers = sorted(markers or [])
    target = max(5.0, min(float(target_duration), a.duration))
    warnings: list[str] = []
    allow_retime = fmt.order == "crescendo"     # montagens: trechos entre lances acelerados
    use_teaser = fmt.teaser if teaser is None else teaser
    if prefs.get("pace"):
        fmt = replace(fmt, context=fmt.context * max(0.4, min(2.0, float(prefs["pace"]))))
    if prefs.get("order") in ("chrono", "crescendo"):
        fmt = replace(fmt, order=prefs["order"])
    min_kills = int(prefs.get("min_kills") or 0) if kills else 0
    limited = False         # o pedido ("só os 3K") limitou a duração

    def only_big(seqs: list[Seq]) -> list[Seq]:
        if not min_kills:
            return seqs
        big = [x for x in seqs if x.kills >= min_kills or x.forced]
        return big or seqs

    pct = profile.peak_percentile
    events = collect_events(ctx, kills, pct, markers)
    seqs = only_big(make_seqs(ctx, events, fmt, allow_retime))
    if min_kills:
        if not any(x.kills >= min_kills for x in seqs):
            warnings.append(f"Não achei lances com {min_kills} ou mais abates: usei os melhores lances.")
            min_kills = 0
        else:
            room = seq_length(seqs) * 1.15
            if room < target and target < a.duration - 0.5:
                n_big = sum(x.kills >= min_kills for x in seqs)
                warnings.append(f"Só há {n_big} lance(s) com {min_kills}+ abates: o vídeo ficou com "
                                f"{int(room // 60)}:{int(room % 60):02d} em vez de completar com lances menores.")
                target = max(5.0, room)
                limited = True

    if target >= a.duration - 0.5:
        timeline = [make_clip(0, a.duration, label="Vídeo completo", score=1.0, kind="full")]
    else:
        while seq_length(seqs) < target * 1.15 and pct > 40:
            pct -= 10
            more = only_big(make_seqs(ctx, collect_events(ctx, kills, pct, markers), fmt, allow_retime))
            seqs = more if seq_length(more) > seq_length(seqs) else seqs
        if seq_length(seqs) < target * 0.9 and not limited:
            warnings.append("Poucos destaques para a duração pedida: completei com mais contexto em volta "
                            "dos lances. Considere uma duração menor.")
        use_teaser = use_teaser and target >= 60 and bool(seqs)
        budget = target
        timeline: list[dict] = []
        for _ in range(6):
            teaser_clips: list[dict] = []
            b = budget
            if use_teaser:
                best = max(seqs, key=lambda s: s.score)
                c = best.climax
                ts = max(0.0, c.t - profile.teaser_seconds * 0.65)
                te = min(a.duration, ts + profile.teaser_seconds)
                teaser_clips = [make_clip(ts, te, label="Abertura (gancho)", score=best.score, kind="teaser",
                                          kills=best.kills)]
                b -= te - ts
            chosen = select_for_duration(ctx, [_copy_seq(s) for s in seqs], b, allow_retime)
            if seq_length(chosen) < b - 0.5:
                chosen = expand_to_fill(ctx, chosen, b)
            ordered = order_seqs(chosen, fmt.order)
            frac = profile.effects_top_fraction * (1.6 if fmt.order == "crescendo" else 1.0)
            fx_idx = fx_selection(ordered, frac) if effects else set()
            body: list[dict] = []
            for i, s in enumerate(ordered):
                body += seq_to_clips(s, profile, fx=i in fx_idx)
            timeline = teaser_clips + body
            over = timeline_length(timeline) - target
            if abs(over) <= 0.5:
                break
            budget -= over
        fit_exact(timeline, target, a.duration)
    # Emendas: dissolver curto entre os lances num vídeo contado em ordem, zoom/chicote/flash em montagem.
    style = "dinamico" if fmt.order == "crescendo" else JOIN_DEFAULT
    apply_joins(timeline, style)

    if profile.regions and not kills:
        warnings.append("Nenhum abate detectado no kill feed. Se o seu HUD não está na posição padrão "
                        "(ou é ultrawide/reduzido), a detecção usa só áudio e movimento.")

    auto = auto_color(a)
    shorts = build_shorts(ctx, seqs, shorts_count, tiktok60)
    if prefs.get("platforms"):
        keep = set(prefs["platforms"]) | ({"tiktok60"} if tiktok60 and "tiktok" in prefs["platforms"] else set())
        shorts = [x for x in shorts if x["platform"] in keep]
    for sh in shorts:           # vertical: corte seco no lance, movimento entre lances diferentes
        apply_joins(sh["clips"], "dinamico")
    curve_vals = [round(float(x), 3) for x in ctx.curve]
    result = {
        "mode": mode,
        "mode_label": profile.label,
        "format": fmt.key,
        "format_label": fmt.label,
        "target_duration": round(target, 2),
        "timeline": timeline,
        "shorts": shorts,
        "joins": {"style": style, "audio": JOIN_STYLES[style].audio},
        "color": combine_color(auto, profile.color),
        "color_auto": auto,
        "color_look": profile.color,
        "audio": dict(profile.audio),
        "curve": {"hop": a.hop, "values": curve_vals},
        "events": [{"t": round(e.t, 2), "v": round(min(e.v, 1.5), 3), "kill": e.kill, "own": e.own}
                   for e in collect_events(ctx, kills, profile.peak_percentile, [])],
        "kills": kills,
        "dead": ranges(ctx.dead, a.hop),
        "warnings": warnings,
    }
    if info is not None:
        result["audio"]["tracks"] = default_tracks(info, a.meta.get("tracks"))
    return result


def _copy_seq(s: Seq) -> Seq:
    return Seq(list(s.events), [Part(p.start, p.end, p.speed) for p in s.parts], s.label, s.kills)


def fit_exact(timeline: list[dict], target: float, duration: float) -> None:
    """Ajuste fino para bater a duração pedida (±0,1 s).

    Só mexe no fim do último clipe de cada sequência (nunca cria sobreposição
    com o pedaço seguinte da mesma sequência).
    """
    for _ in range(6):
        diff = target - timeline_length(timeline)
        if abs(diff) <= 0.1:
            return
        last_of_group: dict[str, dict] = {}
        for c in timeline:
            if c.get("enabled", True):
                last_of_group[c["group"]] = c
        cands = [c for c in last_of_group.values()
                 if c.get("kind") != "teaser" and abs(c["speed"] - 1.0) < 1e-6 and c["zoom"] <= 1.0]
        if not cands:
            return
        if diff > 0:
            room = [c for c in cands if c["end"] < duration - 0.05]
            if not room:
                return
            c = max(room, key=lambda x: x["score"])
            c["end"] = round(min(duration, c["end"] + diff), 3)
        else:
            c = min(cands, key=lambda x: x["score"])
            c["end"] = round(max(c["start"] + 0.5, c["end"] + diff), 3)


def apply_edit(p: dict, edit: dict, keep_user: bool = True) -> None:
    """Aplica uma pré-edição nova, preservando o que é do usuário (música, faixas, marcadores)."""
    old_audio = p.get("audio") or {}
    p.update({k: edit[k] for k in ("mode", "mode_label", "format", "format_label", "target_duration", "timeline",
                                   "shorts", "color", "color_auto", "color_look", "curve", "events", "kills",
                                   "dead", "warnings")})
    old_joins = p.get("joins") or {}
    p["joins"] = edit["joins"]
    if keep_user and old_joins.get("user"):      # estilo de emenda escolhido à mão continua valendo
        p["joins"] = joins_of(p | {"joins": old_joins})
        apply_joins(p["timeline"], p["joins"]["style"])
    audio = dict(edit["audio"])
    if keep_user and old_audio:
        for k in ("music_volume", "music_offset", "ducking"):
            if k in old_audio:
                audio[k] = old_audio[k]
        if old_audio.get("tracks"):
            audio["tracks"] = old_audio["tracks"]
    p["audio"] = audio
    if p.get("lut"):
        p["color"]["lut"] = True
    p["subtitles"] = []
    for k in ("subtitles_edited", "subtitles_sig"):    # a edição nova invalida as legendas do principal
        p.pop(k, None)
    p["edit_version"] = int(p.get("edit_version", 0)) + 1
