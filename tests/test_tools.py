"""Ferramentas de edição (sem vídeo): congelar, transições, volume por clipe, textos, efeitos e logo."""

from __future__ import annotations

import pytest

from thausem import overlay, render, sfx
from thausem.autoedit import make_clip
from thausem.retime import FREEZE_SPAN, clip_out_length, clip_pieces, src_to_out_in_clip, timeline_length


def _freeze(t: float, hold: float, **kw) -> dict:
    return {"start": t, "end": t + FREEZE_SPAN, "freeze": True, "hold": hold, **kw}


# ---------------------------------------------------------------------------
# Congelar quadro
# ---------------------------------------------------------------------------

def test_freeze_clip_lasts_hold():
    c = _freeze(12.0, 1.5)
    ps = clip_pieces(c)
    assert len(ps) == 1 and ps[0].start == pytest.approx(12.0)
    assert clip_out_length(c) == pytest.approx(1.5)
    assert src_to_out_in_clip(c, 12.02) is None          # não "toca" a origem
    assert timeline_length([make_clip(0, 12), c, make_clip(12, 20)]) == pytest.approx(21.5)


def test_freeze_hold_is_clamped_and_span_fixed():
    out = render.sanitize_clips([{"start": 99.0, "end": 200.0, "freeze": True, "hold": 50}], 30.0)
    assert len(out) == 1
    c = out[0]
    assert c["end"] - c["start"] == pytest.approx(FREEZE_SPAN) and c["end"] <= 30.0
    assert clip_out_length(c) == pytest.approx(10.0)      # limite de 10 s
    assert c["speed"] == 1.0


def test_freeze_gets_own_segment():
    clips = render.sanitize_clips([make_clip(0, 5), _freeze(5.0, 1.0), make_clip(5, 9)], 30)
    segs = render.plan_segments(clips)
    assert [s.kind for s in segs] == ["clip", "freeze", "clip"]
    assert segs[1].out_len == pytest.approx(1.0) and segs[2].out_start == pytest.approx(6.0)


# ---------------------------------------------------------------------------
# Transições
# ---------------------------------------------------------------------------

def test_transitions_are_limited_and_keep_duration():
    raw = [make_clip(0, 4), {**make_clip(10, 10.5), "transition": "black", "transition_dur": 2.0},
           {**make_clip(20, 22), "transition": "dissolve", "transition_dur": 2.0},
           {**make_clip(30, 34), "transition": "flash", "transition_dur": 0.01}]
    clips = render.sanitize_clips(raw, 60)
    a, b, c, d = clips
    # escurecer: no máximo o tamanho do clipe (0,5 s); o anterior escurece junto
    assert b["_tin"]["kind"] == "black" and b["_tin"]["d"] == pytest.approx(0.5)
    assert a["_tout"] == {"kind": "black", "d": pytest.approx(0.5)}
    # dissolver: até 60% do clipe, continua a origem do anterior no fim dele
    assert c["_tin"]["kind"] == "dissolve" and c["_tin"]["d"] == pytest.approx(0.6 * 2)
    assert c["_tin"]["cont_t"] == pytest.approx(10.5) and not c["_tin"]["frozen"]
    # curta demais: some
    assert d["_tin"] is None
    assert timeline_length(clips) == pytest.approx(4 + 0.5 + 2 + 4)


def test_first_clip_dissolve_becomes_fade_from_black():
    clips = render.sanitize_clips([{**make_clip(0, 3), "transition": "dissolve"}], 60)
    tin = clips[0]["_tin"]
    assert tin["kind"] == "black" and tin["first"]
    op, color = render.dip_at(clips[0], 0.0, 3.0)
    assert op == pytest.approx(1.0) and color == "black"
    assert render.dip_at(clips[0], 1.0, 3.0)[0] == 0.0


def test_dissolve_at_end_of_source_freezes():
    clips = render.sanitize_clips([make_clip(10, 29.9), {**make_clip(0, 4), "transition": "dissolve"}], 30.0)
    assert clips[1]["_tin"]["frozen"]


def test_dip_curve_black_and_flash():
    clips = render.sanitize_clips([make_clip(0, 4), {**make_clip(10, 14), "transition": "black", "transition_dur": 0.4},
                                   {**make_clip(20, 24), "transition": "flash", "transition_dur": 0.3}], 60)
    a, b, c = clips
    assert render.dip_at(a, 3.99, 4.0)[0] == pytest.approx(0.95, abs=0.06)     # fim do anterior: quase preto
    assert render.dip_at(a, 3.0, 4.0)[0] == 0.0
    assert render.dip_at(b, 0.0, 4.0) == (pytest.approx(1.0), "black")
    assert render.dip_at(b, 0.2, 4.0)[0] == pytest.approx(0.0)
    assert render.dip_at(c, 0.0, 4.0) == (pytest.approx(1.0), "white")
    assert render.dip_at(c, 0.15, 4.0)[0] == pytest.approx(0.5)


# ---------------------------------------------------------------------------
# Volume por clipe e emendas do áudio
# ---------------------------------------------------------------------------

def test_volume_and_mute_split_segments_and_ramp():
    clips = render.sanitize_clips([make_clip(0, 3), {**make_clip(3, 6), "volume": 0.5},
                                   {**make_clip(6, 9), "mute": True}], 60)
    assert [render.clip_gain(c) for c in clips] == [1.0, 0.5, 0.0]
    segs = render.plan_segments(clips)
    assert len(segs) == 1 and len(segs[0].items) == 3       # mesma origem, mas sem juntar volumes diferentes
    aps = render._audio_pieces(segs[0])
    assert [ap.gain for ap in aps] == [1.0, 0.5, 0.0]
    assert aps[0].edge_out == pytest.approx(0.012) and aps[1].edge_in == pytest.approx(0.012)


def test_speed_ramp_splice_is_declicked():
    clips = render.sanitize_clips([make_clip(10, 14, speed=0.5, ramp=0.2)], 60)
    aps = render._audio_pieces(render.plan_segments(clips)[0])
    assert len(aps) > 1
    assert all(ap.edge_in > 0 for ap in aps[1:]) and all(ap.edge_out > 0 for ap in aps[:-1])


# ---------------------------------------------------------------------------
# Textos livres
# ---------------------------------------------------------------------------

def test_ass_color():
    assert overlay.ass_color("#FF8800") == "&H0088FF&"
    assert overlay.ass_color("nada") == "&HFFFFFF&"


@pytest.mark.parametrize("style,anim,needle", [("outline", "pop", r"\fscx70"), ("box", "fade", r"\fad("),
                                              ("shadow", "slide", r"\move(")])
def test_text_events(style, anim, needle):
    t = {"text": "ACE!\nclutch 1v4", "start": 1.0, "end": 3.0, "x": 0.5, "y": 0.25, "size": 0.1,
         "color": "#FFD400", "style": style, "anim": anim}
    ev = overlay.text_events([t], 1920, 1080)
    assert len(ev) == 1
    line = ev[0]
    assert line.startswith("Dialogue: 4,0:00:01.00,0:00:03.00,Txt")
    assert r"\fs108" in line and r"\1c&H00D4FF&" in line and needle in line
    assert "ACE!\\Nclutch 1v4" in line
    assert r"\pos(960,270)" in line or r"\move(960," in line


def test_text_events_skip_empty_and_clip_to_duration():
    ev = overlay.text_events([{"text": "  ", "start": 0, "end": 2}, {"text": "fim", "start": 9, "end": 20}],
                             1080, 1920, duration=10)
    assert len(ev) == 1 and ",0:00:10.00," in ev[0]


# ---------------------------------------------------------------------------
# Efeitos sonoros e logo
# ---------------------------------------------------------------------------

def test_manual_sfx_hit_on_marked_time():
    p = {"audio": {"sfx": 0}, "sfx_marks": [{"name": "whoosh", "t": 5.0, "volume": 0.7},
                                           {"name": "impact", "t": 2.0}, {"name": "pop", "t": 4.0, "volume": 0},
                                           {"name": "inexistente", "t": 1.0}]}
    ev = render.sfx_events(p, None, [], 30, 30)
    assert [e[0] for e in ev] == ["impact", "whoosh"]
    assert ev[1][1] == pytest.approx(5.0 - sfx.LEAD["whoosh"]) and ev[1][2] == pytest.approx(0.7)
    # num corte vertical valem as marcas do corte, não as do vídeo principal
    assert render.sfx_events(p, {"sfx_marks": []}, [], 30, 15) == []


def test_sfx_assets_are_generated(tmp_path):
    paths = sfx.ensure_assets(tmp_path)
    assert set(paths) == set(sfx.SOUNDS) == set(sfx.LEAD)
    for f in paths.values():
        assert f.exists() and f.stat().st_size > 1000


def test_logo_respects_vertical_safe_area():
    p = {"logo": {"file": "logo.png", "width": 400, "height": 200, "pos": "br", "size": 0.2, "opacity": 0.5}}
    box = render.logo_box(p, {"platform": "tiktok"}, 1080, 1920)
    assert box["w"] == 216 and box["h"] == 108 and box["opacity"] == 0.5
    assert box["y"] + box["h"] <= 1920 * (1 - 0.22)              # acima da legenda/botões do app
    assert box["x"] + box["w"] <= 1080 * (1 - 0.12)              # longe dos botões laterais
    assert render.logo_box({"logo": {**p["logo"], "shorts": False}}, {"platform": "tiktok"}, 1080, 1920) is None
    top = render.logo_box({"logo": {**p["logo"], "pos": "tl"}}, None, 1920, 1080)
    assert top["x"] == top["y"] == int(1080 * 0.035)
