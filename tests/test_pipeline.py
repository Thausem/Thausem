"""Análise e pré-edição com um vídeo sintético (abates em tempos conhecidos)."""

from __future__ import annotations

import pytest

from conftest import DURATION, KILLS
from thausem import analysis, autoedit, media
from thausem.profiles import PROFILES, SHORT_PLATFORMS, get_profile, short_rule
from thausem.retime import timeline_length


def test_probe(cs2_sample):
    info = media.probe(cs2_sample)
    assert abs(info["duration"] - DURATION) < 0.2
    assert info["has_audio"] and (info["width"], info["height"]) == (640, 360)
    assert info["audio_tracks"][0]["title"] == "Jogo"


def test_cs2_kill_feed_detects_every_kill(cs2):
    _, a = cs2
    kills = analysis.kill_events(a, get_profile("cs2"))
    times = [k["t"] for k in kills]
    for k in KILLS:
        assert any(abs(k - t) <= 0.6 for t in times), (k, times)
    assert len(kills) <= len(KILLS) + 1, times      # sem falsos positivos em série
    assert all(k["own"] for k in kills), kills       # borda vermelha = abate seu


@pytest.mark.parametrize("mode", list(PROFILES))
@pytest.mark.parametrize("target", [15, 30, 50])
def test_hits_target_duration(cs2, mode, target):
    info, a = cs2
    p = autoedit.auto_edit(a, mode, target, info=info)
    assert abs(timeline_length(p["timeline"]) - target) <= 0.15, timeline_length(p["timeline"])
    for c in p["timeline"]:
        assert 0 <= c["start"] < c["end"] <= a.duration + 1e-6


@pytest.mark.parametrize("mode", list(PROFILES))
def test_target_close_to_source_length(cs2, mode):
    """Pedido perto da duração do vídeo: devolve acelerados e fecha cortes até bater."""
    _, a = cs2
    p = autoedit.auto_edit(a, mode, 90)
    assert abs(timeline_length(p["timeline"]) - 90) <= 0.15, timeline_length(p["timeline"])
    srcs = sorted((c["start"], c["end"]) for c in p["timeline"] if c["kind"] != "teaser")
    for (s0, e0), (s1, e1) in zip(srcs, srcs[1:]):
        assert s1 >= e0 - 1e-6, (s0, e0, s1, e1)      # sem repetir trecho


def test_full_length_keeps_whole_video(cs2):
    _, a = cs2
    p = autoedit.auto_edit(a, "lol", 10_000)
    assert len(p["timeline"]) == 1 and p["timeline"][0]["kind"] == "full"


def test_strongest_kills_are_in_the_cut(cs2):
    _, a = cs2
    p = autoedit.auto_edit(a, "cs2", 25)
    covered = [k for k in KILLS if any(c["start"] <= k <= c["end"] for c in p["timeline"])]
    # o 3K (40 / 41,5 / 47) tem que estar inteiro
    assert {40.0, 41.5, 47.0} <= set(covered), covered


def test_multi_kill_round_is_labelled(cs2):
    _, a = cs2
    p = autoedit.auto_edit(a, "cs2", 30)
    labels = {c["label"] for c in p["timeline"]}
    assert "3K" in labels and "2K" in labels, labels
    assert "ACE" not in labels, labels


def test_cs2_round_never_has_more_than_five_kills(tmp_path):
    """6 abates em sequência: o 6º é de outro round (CS2 é 5 contra 5)."""
    from make_sample import make_sample
    path = tmp_path / "six.mp4"
    make_sample(str(path), 50.0, [5.0, 10.0, 15.0, 20.0, 25.0, 30.0], size="640x360")
    info = media.probe(path)
    a = analysis.analyze(path, info, [get_profile("cs2")])
    p = autoedit.auto_edit(a, "cs2", 40)
    per_group: dict[str, int] = {}
    for c in p["timeline"]:
        per_group[c["group"]] = max(per_group.get(c["group"], 0), c["kills"])
    assert max(per_group.values()) <= 5, per_group


def test_fragmovie_puts_best_play_last(cs2):
    _, a = cs2
    p = autoedit.auto_edit(a, "cs2", 30, fmt_key="fragmovie")
    groups: list[tuple[str, float]] = []
    for c in p["timeline"]:
        if not groups or groups[-1][0] != c["group"]:
            groups.append((c["group"], c["score"]))
    assert groups[-1][1] == max(s for _, s in groups)


def test_highlights_open_with_teaser_when_long_enough(cs2):
    _, a = cs2
    p = autoedit.auto_edit(a, "cs2", 60, fmt_key="highlights")
    assert p["timeline"][0]["kind"] == "teaser"
    short = autoedit.auto_edit(a, "cs2", 30, fmt_key="highlights")
    assert short["timeline"][0]["kind"] != "teaser"      # vídeo curto não repete o lance


def test_jump_cuts_and_sped_up_gaps(cs2):
    """Entre abates do mesmo round: trecho acelerado (perto) ou corte seco (longe)."""
    _, a = cs2
    p = autoedit.auto_edit(a, "cs2", 45, fmt_key="fragmovie")
    seq = [c for c in p["timeline"] if c["start"] <= 47.0 and c["end"] >= 40.0]
    assert seq, p["timeline"]
    assert any(c["speed"] > 1.0 for c in p["timeline"]) or len({c["group"] for c in seq}) == 1


@pytest.mark.parametrize("mode", list(PROFILES))
def test_shorts_respect_platform_ranges(cs2, mode):
    _, a = cs2
    p = autoedit.auto_edit(a, mode, 30, shorts_count=2)
    assert {s["platform"] for s in p["shorts"]} == set(SHORT_PLATFORMS)
    prof = get_profile(mode)
    for s in p["shorts"]:
        lo, hi, _ideal = short_rule(prof, s["platform"])
        length = timeline_length(s["clips"])
        assert lo - 0.5 <= length <= hi + 0.5, (mode, s["platform"], length)
        assert s["hook_text"] and s["layout"] in ("crop", "blur", "split")


def test_shorts_start_right_before_the_action(cs2):
    _, a = cs2
    p = autoedit.auto_edit(a, "cs2", 30, shorts_count=1)
    prof = get_profile("cs2")
    for s in p["shorts"]:
        first = s["clips"][0]
        kills_in = [k for k in KILLS if first["start"] <= k <= first["end"]]
        if kills_in:   # gancho: a 1ª ação nos primeiros ~2 s
            assert kills_in[0] - first["start"] <= prof.hook_pre + 1.5, (first, kills_in)


def test_cs2_shorts_keep_hud_and_callouts(cs2):
    _, a = cs2
    p = autoedit.auto_edit(a, "cs2", 30)
    assert all(s["hud"] and s["callouts"] for s in p["shorts"])
    free = autoedit.auto_edit(a, "free", 30)
    assert not any(s["callouts"] for s in free["shorts"])


def test_effects_only_in_game_modes(cs2):
    _, a = cs2
    free = autoedit.auto_edit(a, "free", 30)
    cs2_edit = autoedit.auto_edit(a, "cs2", 30)
    assert all(c["zoom"] == 1 and c["speed"] >= 1 for c in free["timeline"])
    assert any(c["speed"] < 1 and c["zoom"] > 1 for c in cs2_edit["timeline"])
    assert autoedit.auto_edit(a, "cs2", 30, effects=False)["timeline"]


def test_markers_are_always_included(cs2):
    _, a = cs2
    p = autoedit.auto_edit(a, "cs2", 20, markers=[65.0])
    assert any(c["start"] <= 65.0 <= c["end"] for c in p["timeline"]), p["timeline"]


def test_color_is_bounded_and_look_applied(cs2):
    _, a = cs2
    p = autoedit.auto_edit(a, "lol", 30)
    col = p["color"]
    for k, (lo, hi) in autoedit.COLOR_LIMITS.items():
        assert lo <= col[k] <= hi, (k, col[k])
    assert col["saturation"] >= p["color_auto"]["saturation"]   # look do LoL satura mais


def test_lol_grey_death_screen_is_marked_and_avoided(grey_sample):
    info = media.probe(grey_sample)
    a = analysis.analyze(grey_sample, info, list(PROFILES.values()))
    p = autoedit.auto_edit(a, "lol", 14, info=info)
    dead = sum(max(0.0, min(e, 32.0) - max(s, 20.0)) for s, e in p["dead"])
    assert dead >= 8.0, p["dead"]          # quase toda a tela cinza foi marcada
    inside = sum(max(0.0, min(c["end"], 31.0) - max(c["start"], 21.0)) for c in p["timeline"])
    assert inside <= 3.0, p["timeline"]    # e quase nada dela entrou no corte


def test_default_tracks(cs2):
    info, a = cs2
    tracks = autoedit.default_tracks(info, a.meta.get("tracks"))
    assert tracks[0]["role"] == "game" and tracks[0]["volume"] == 1.0


def test_channel_check_finds_one_sided_mic():
    import numpy as np
    t = np.linspace(0, 1, 16000, endpoint=False)
    st = np.stack([0.3 * np.sin(2 * np.pi * 220 * t), np.zeros_like(t)], axis=1)
    assert analysis.channel_check(st)["mono_fix"] == "left"
    st2 = np.stack([st[:, 0], st[:, 0] * 0.9], axis=1)
    assert analysis.channel_check(st2)["mono_fix"] is None


def test_damaged_recording_does_not_hang(tmp_path, cs2_sample):
    """Gravação com trechos corrompidos: o FFmpeg escreve muitos erros no stderr.
    Antes, o pipe enchia e a análise ficava esperando para sempre."""
    import random
    import subprocess
    import threading
    ts = tmp_path / "ok.ts"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(cs2_sample), "-t", "40", "-c", "copy", str(ts)],
                   check=True)
    data = bytearray(ts.read_bytes())
    rnd = random.Random(1)
    for pos in range(100_000, len(data) - 1000, 1_500):
        for k in range(6):
            data[pos + 4 + k] = rnd.randrange(256)
    bad = tmp_path / "bad.ts"
    bad.write_bytes(bytes(data))
    info = media.probe(bad)
    out: list = []
    th = threading.Thread(target=lambda: out.append(analysis.analyze(bad, info, list(PROFILES.values()))),
                          daemon=True)
    th.start()
    th.join(90)
    assert not th.is_alive(), "a análise travou"
    assert out and out[0].duration > 30
