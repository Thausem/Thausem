"""Testes ponta a ponta com um vídeo sintético (abates em tempos conhecidos)."""

from __future__ import annotations

import importlib
import time
from pathlib import Path

import pytest

from thausem import analysis, autoedit, media, render
from thausem.profiles import PLATFORMS, PROFILES, SHORT_PLATFORMS

from make_sample import make_sample

KILLS = [10.0, 24.0, 25.5, 40.0, 52.0]


@pytest.fixture(scope="session")
def sample(tmp_path_factory) -> Path:
    p = tmp_path_factory.mktemp("media") / "cs2.mp4"
    make_sample(str(p), 64.0, KILLS, size="320x180")
    return p


@pytest.fixture(scope="session")
def analyzed(sample):
    info = media.probe(sample)
    return info, analysis.analyze(sample, info, list(PROFILES.values()))


def test_probe(sample):
    info = media.probe(sample)
    assert abs(info["duration"] - 64) < 0.2
    assert info["has_audio"] and info["width"] == 320


def test_cs2_detects_every_kill(analyzed):
    _, a = analyzed
    p = autoedit.auto_edit(a, "cs2", 30)
    events = [e["t"] for e in p["events"]]
    for k in KILLS:
        assert any(abs(k - t) <= 0.6 for t in events), (k, events)


@pytest.mark.parametrize("mode", list(PROFILES))
@pytest.mark.parametrize("target", [20, 45])
def test_hits_target_duration(analyzed, mode, target):
    _, a = analyzed
    p = autoedit.auto_edit(a, mode, target)
    assert abs(autoedit.timeline_length(p["timeline"]) - target) <= 1.0
    for c in p["timeline"]:
        assert 0 <= c["start"] < c["end"] <= a.duration + 1e-6


def test_full_length_keeps_whole_video(analyzed):
    _, a = analyzed
    p = autoedit.auto_edit(a, "lol", 10_000)
    assert len(p["timeline"]) == 1 and p["timeline"][0]["kind"] == "full"


def test_selected_clips_cover_strongest_kills(analyzed):
    _, a = analyzed
    p = autoedit.auto_edit(a, "cs2", 25)
    covered = [k for k in KILLS if any(c["start"] <= k <= c["end"] for c in p["timeline"])]
    assert len(covered) >= 3


def test_shorts_respect_platform_ranges(analyzed):
    _, a = analyzed
    p = autoedit.auto_edit(a, "cs2", 30, shorts_count=3)
    assert {s["platform"] for s in p["shorts"]} == set(SHORT_PLATFORMS)
    for s in p["shorts"]:
        spec = PLATFORMS[s["platform"]]
        length = autoedit.timeline_length(s["clips"])
        assert spec["min_duration"] - 1 <= length <= spec["max_duration"] + 1, (s["platform"], length)


def test_effects_only_in_game_modes(analyzed):
    _, a = analyzed
    free = autoedit.auto_edit(a, "free", 30)
    cs2 = autoedit.auto_edit(a, "cs2", 30)
    assert all(c["speed"] == 1 and c["zoom"] == 1 for c in free["timeline"])
    assert any(c["speed"] < 1 and c["zoom"] > 1 for c in cs2["timeline"])


def test_clean_text_strips_emoji():
    assert render.clean_text("ACE NO CLUTCH 🔥") == "ACE NO CLUTCH"
    assert render.clean_text("ação ✔️ ok") == "ação ok"


def test_render_main_and_short(analyzed, sample, tmp_path):
    info, a = analyzed
    p = autoedit.auto_edit(a, "cs2", 12, shorts_count=1)
    p["source"] = {**info, "path": str(sample)}
    p["export"] = {"resolution": 360, "fps": 30, "quality": "rapida"}
    out = render.render(p, "main", sample, tmp_path / "main.mp4", tmp_path / "w")
    o = media.probe(out)
    assert (o["width"], o["height"]) == (640, 360)
    assert abs(o["duration"] - autoedit.timeline_length(p["timeline"])) < 0.25

    short = p["shorts"][0]
    short["layout"] = "blur"
    out = render.render(p, short["platform"], sample, tmp_path / "short.mp4", tmp_path / "w2",
                        short_id=short["id"])
    o = media.probe(out)
    assert (o["width"], o["height"]) == (1080, 1920)
    assert abs(o["duration"] - autoedit.timeline_length(short["clips"])) < 0.25


def test_api_flow(sample, tmp_path, monkeypatch):
    monkeypatch.setenv("THAUSEM_WORKSPACE", str(tmp_path / "ws"))
    from fastapi.testclient import TestClient
    import thausem.server as server
    server = importlib.reload(server)
    client = TestClient(server.app)

    r = client.post("/api/projects", data={"path": str(sample), "mode": "lol", "target_duration": "20"})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    for _ in range(120):
        p = client.get(f"/api/projects/{pid}").json()
        if p["status"] != "analyzing":
            break
        time.sleep(0.25)
    assert p["status"] == "ready", p.get("message")
    assert p["timeline"] and p["shorts"]

    r = client.post(f"/api/projects/{pid}/autoedit", json={"mode": "cs2", "target_duration": 15})
    assert r.json()["mode"] == "cs2"

    tl = r.json()["timeline"][:1]
    tl[0]["label"] = "editado à mão"
    r = client.put(f"/api/projects/{pid}", json={"timeline": tl})
    assert r.json()["timeline"][0]["label"] == "editado à mão"

    assert client.get(f"/api/projects/{pid}/media", headers={"Range": "bytes=0-99"}).status_code == 206
    assert client.get("/").status_code == 200
