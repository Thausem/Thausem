"""Testes rápidos (sem vídeo): retime, batidas, capítulos, legendas, textos."""

from __future__ import annotations

import numpy as np
import pytest

from thausem import beats, captions, overlay, publish
from thausem.autoedit import make_clip
from thausem.profiles import PLATFORMS, PROFILES, get_profile, public_profiles
from thausem.retime import clip_out_length, clip_pieces, src_to_out, src_to_out_in_clip, timeline_length


# ---------------------------------------------------------------------------
# Velocidade / rampas
# ---------------------------------------------------------------------------

def test_plain_clip_length():
    c = make_clip(10, 20)
    assert clip_out_length(c) == pytest.approx(10)
    assert src_to_out_in_clip(c, 15) == pytest.approx(5)
    assert src_to_out_in_clip(c, 25) is None


@pytest.mark.parametrize("speed,ramp", [(0.5, 0.0), (0.5, 0.2), (1.6, 0.12), (2.0, 0.3)])
def test_ramped_clip_is_consistent(speed, ramp):
    c = make_clip(10, 14, speed=speed, ramp=ramp)
    pieces = clip_pieces(c)
    assert pieces[0].start == pytest.approx(10) and pieces[-1].end == pytest.approx(14)
    for a, b in zip(pieces, pieces[1:]):
        assert a.end == pytest.approx(b.start)
    total = sum(p.out_len for p in pieces)
    assert total == pytest.approx(clip_out_length(c))
    # rampa: fica entre a duração em velocidade normal e a duração na velocidade alvo
    lo, hi = sorted((4.0, 4.0 / speed))
    assert lo - 1e-6 <= total <= hi + 1e-6
    # mapa origem -> saída é crescente
    outs = [src_to_out_in_clip(c, t) for t in np.linspace(10, 13.99, 50)]
    assert all(b >= a for a, b in zip(outs, outs[1:]))


def test_timeline_mapping_skips_disabled_and_cut_parts():
    clips = [make_clip(0, 5), make_clip(10, 15), make_clip(20, 25)]
    clips[1]["enabled"] = False
    assert timeline_length(clips) == pytest.approx(10)
    assert src_to_out(clips, 22) == [pytest.approx(7)]
    assert src_to_out(clips, 12) == []


# ---------------------------------------------------------------------------
# Batidas da música
# ---------------------------------------------------------------------------

def _click_track(bpm: float, seconds: float, sr: int = beats.SR) -> np.ndarray:
    x = np.zeros(int(seconds * sr), dtype=np.float32)
    period = 60.0 / bpm
    t = np.arange(int(0.03 * sr)) / sr
    click = (np.sin(2 * np.pi * 1000 * t) * np.exp(-t * 120)).astype(np.float32)
    k = 0
    while (start := int(round(k * period * sr))) + click.size < x.size:
        x[start:start + click.size] += click * (1.0 if k % 4 == 0 else 0.6)
        k += 1
    return x


@pytest.mark.parametrize("bpm", [90, 128, 150])
def test_tempo_and_beats_on_click_track(bpm):
    x = _click_track(bpm, 20)
    env, fps = beats.onset_envelope(x)
    est = beats.estimate_tempo(env, fps)
    assert min(abs(est - bpm), abs(est - 2 * bpm), abs(est - bpm / 2)) / bpm < 0.03, est
    bt = beats.track_beats(env, fps, est)
    period = 60.0 / bpm
    inner = [b for b in bt if 1.0 < b < 19.0]
    err = [min(abs(b / period - round(b / period)), 1 - abs(b / period - round(b / period))) * period
           for b in inner]
    assert np.median(err) < 0.012, err[:10]       # menos de meio quadro a 30 fps


def test_snap_moves_hard_cuts_onto_beats():
    clips = [make_clip(0, 3.9), make_clip(10, 14.2), make_clip(30, 35)]
    grid = [i * 0.5 for i in range(40)]
    changed = beats.snap_to_beats(clips, grid)
    assert changed == 2
    t = 0.0
    for c in clips[:2]:
        t += clip_out_length(c)
        assert min(abs(t - g) for g in grid) < 1e-6


def test_music_offset_puts_drop_on_climax():
    clips = [make_clip(0, 6), make_clip(6, 7, speed=0.5, zoom=1.15, fx_t=6.2), make_clip(7, 10)]
    clips[1]["score"] = 2.0
    assert beats.climax_time(clips) == pytest.approx(6.0)
    assert beats.suggest_offset({"drop": 20.0}, clips) == pytest.approx(14.0)


# ---------------------------------------------------------------------------
# Capítulos, títulos, hashtags (regras do YouTube)
# ---------------------------------------------------------------------------

def _timeline(lengths: list[float], kind_first: str = "highlight") -> list[dict]:
    out, t = [], 0.0
    for i, L in enumerate(lengths):
        c = make_clip(t, t + L, label=f"Lance {i}", score=float(i), kind=kind_first if i == 0 else "highlight",
                      kills=1)
        out.append(c)
        t += L + 5
    return out


def test_chapters_follow_youtube_rules():
    proj = {"mode": "cs2", "timeline": _timeline([12, 4, 15, 20, 3])}
    ch = publish.chapters(proj)
    assert ch["ok"]
    items = ch["items"]
    assert items[0]["t"] == 0 and len(items) >= 3
    ends = [x["t"] for x in items[1:]] + [timeline_length(proj["timeline"])]
    for it, end in zip(items, ends):
        assert end - it["t"] >= publish.CHAPTER_MIN - 1e-6, items


def test_chapters_refused_when_too_short():
    ch = publish.chapters({"mode": "cs2", "timeline": _timeline([12, 11])})
    assert not ch["ok"] and ch["reason"]


@pytest.mark.parametrize("mode", list(PROFILES))
def test_youtube_meta_limits(mode):
    proj = {"mode": mode, "timeline": _timeline([30, 40, 35, 45], kind_first="teaser")}
    m = publish.youtube_meta(proj)
    assert all(len(t) <= 100 for t in m["titles"])
    assert 1 <= len(m["hashtags"]) <= 3          # as 3 primeiras aparecem acima do título
    assert len(get_profile(mode).hashtags) <= 15  # acima de 15 o YouTube ignora todas
    assert m["chapters"]["items"][0]["title"] == "Abertura"


def test_short_meta_adds_shorts_hashtag():
    proj = {"mode": "lol", "timeline": []}
    m = publish.short_meta(proj, {"platform": "shorts", "hook_text": "TEAMFIGHT INSANA"})
    assert m["hashtags"][0] == "#shorts"
    assert m["caption"].startswith("Teamfight insana")
    assert len(m["title"]) <= 100


def test_text_helpers():
    assert publish.duration_words(60) == "60 segundos"
    assert publish.duration_words(100) == "2 minutos"
    assert publish.duration_words(65 * 1) == "65 segundos"
    assert publish.duration_words(61 * 60) == "61 minutos"
    assert publish.duration_words(70) == "70 segundos"
    assert publish.duration_words(95) == "2 minutos"
    assert publish.nice_case("3K LIMPO NO CLUTCH") == "3K limpo no clutch"
    assert publish.fmt_ts(3725) == "1:02:05" and publish.fmt_ts(65.9) == "01:05"


# ---------------------------------------------------------------------------
# Legendas e textos na tela
# ---------------------------------------------------------------------------

WORDS = [
    {"start": 10.0, "end": 10.3, "text": "olha", "p": 0.9},
    {"start": 10.35, "end": 10.6, "text": "esse", "p": 0.9},
    {"start": 10.65, "end": 11.0, "text": "flick!", "p": 0.9},
    {"start": 11.1, "end": 11.4, "text": "que", "p": 0.9},
    {"start": 11.45, "end": 11.9, "text": "isso", "p": 0.9},
    {"start": 30.0, "end": 30.4, "text": "cortado", "p": 0.9},
    {"start": 12.0, "end": 12.3, "text": "ruído", "p": 0.05},
]


def test_words_follow_the_edit():
    clips = [make_clip(9, 12), make_clip(40, 45)]
    ws = captions.words_for_clips(WORDS, clips)
    assert [w["text"] for w in ws] == ["olha", "esse", "flick!", "que", "isso"]   # sem cortada/ruído
    assert ws[0]["start"] == pytest.approx(1.0)
    slow = [make_clip(9, 12, speed=0.5)]
    ws2 = captions.words_for_clips(WORDS, slow)
    assert ws2[0]["start"] == pytest.approx(2.0)   # câmera lenta: legenda acompanha


def test_vertical_captions_are_short_uppercase_blocks():
    caps = captions.build_captions(WORDS, [make_clip(9, 12)], vertical=True)
    assert all(len(c["words"]) <= 3 and len(c["text"]) <= 16 for c in caps)
    assert all(c["text"] == c["text"].upper() for c in caps)
    assert caps[0]["text"] == "OLHA ESSE FLICK!"       # quebra no fim da frase; "!" e "?" ficam
    assert caps[1]["text"] == "QUE ISSO"


def test_landscape_captions_keep_case():
    caps = captions.build_captions(WORDS, [make_clip(9, 12)], vertical=False)
    assert caps[0]["text"].startswith("olha esse flick")


def test_ass_vertical_karaoke_vs_landscape():
    caps = captions.build_captions(WORDS, [make_clip(9, 12)], vertical=True)
    short = {"platform": "tiktok", "hook_text": "ESPERA O FINAL 🔥", "hook_seconds": 2.0,
             "captions": caps, "captions_enabled": True}
    ass = overlay.build_ass(short, 1080, 1920)
    assert "Style: Hook" in ass and "ESPERA O FINAL" in ass and "🔥" not in ass
    assert ass.count(",Caption,") >= len(WORDS) - 2          # uma linha por palavra destacada
    assert "\\c&H0000E5FF&" in ass
    land = captions.build_captions(WORDS, [make_clip(9, 12)], vertical=False)
    ass2 = overlay.build_ass({"platform": "youtube", "hook_text": "", "captions": land}, 1920, 1080)
    assert "olha esse flick" in ass2 and "\\c&H0000E5FF&" not in ass2


def test_cs2_callouts_count_kills():
    short = {"clips": [make_clip(0, 20)], "callouts": True}
    kills = [{"t": 2.0, "own": True}, {"t": 4.0, "own": True}, {"t": 9.0, "own": True}, {"t": 10, "own": False}]
    assert [lab for _, lab in overlay.callout_times(short, kills, own_only=True)] == ["2K", "3K"]


def test_clean_text_and_srt():
    assert overlay.clean_text("ACE NO CLUTCH 🔥") == "ACE NO CLUTCH"
    assert overlay.clean_text("ação ✔️ ok") == "ação ok"
    srt = overlay.to_srt([{"start": 0.5, "end": 61.25, "text": "oi"}])
    assert srt.startswith("1\n00:00:00,500 --> 00:01:01,250\noi")


def test_transcribe_ranges():
    r = captions.merge_ranges([(10, 12), (12.5, 14), (30, 31)], pad=0.4, gap=1.5, duration=31.2)
    assert r == [(9.6, 14.4), (29.6, 31.2)]
    assert captions.subtract([(0, 10)], [(2, 4), (6, 9.8)]) == [(0, 2), (4, 6)]


# ---------------------------------------------------------------------------
# Perfis e plataformas
# ---------------------------------------------------------------------------

def test_profiles_are_consistent():
    pub = {p["key"]: p for p in public_profiles()}
    assert set(pub) == {"free", "lol", "cs2"}
    for p in PROFILES.values():
        for f in p.formats:
            assert f.min_s <= f.ideal_s <= f.max_s, (p.key, f.key)
        for plat, (lo, hi, ideal) in p.short_rules.items():
            assert lo <= ideal <= hi, (p.key, plat)
    # padrões de duração pesquisados (ver docs/ANALISE.md)
    lol = {f.key: f for f in PROFILES["lol"].formats}
    cs2 = {f.key: f for f in PROFILES["cs2"].formats}
    assert (lol["highlights"].min_s, lol["highlights"].max_s) == (480, 720)     # 8-12 min
    assert (cs2["fragmovie"].min_s, cs2["fragmovie"].max_s) == (60, 180)        # 1-3 min
    assert cs2["fragmovie"].order == "crescendo"                               # melhor por último
    assert PROFILES["free"].short_rules["tiktok60"][0] > 60                      # Recompensas: > 1 min
    for key in ("tiktok", "reels", "shorts"):
        spec = PLATFORMS[key]
        assert (spec["width"], spec["height"]) == (1080, 1920) and spec["loudness"] == -14.0
