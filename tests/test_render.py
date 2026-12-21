"""Exportação de verdade (FFmpeg): duração exata, loudness, cor, tamanho dos cortes."""

from __future__ import annotations

import json
import subprocess

import pytest

from thausem import autoedit, media, render
from thausem.retime import timeline_length


def _stream(path, kind):
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams", "-show_format",
                          str(path)], capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    return next(s for s in data["streams"] if s["codec_type"] == kind), data["format"]


@pytest.fixture(scope="module")
def project(cs2, cs2_sample):
    info, a = cs2
    p = autoedit.auto_edit(a, "cs2", 20, shorts_count=1, info=info)
    p.update(source={**info, "path": str(cs2_sample)}, name="teste",
             export={"resolution": 360, "quality": "rapida"})
    return p


def test_main_render_specs(project, cs2_sample, tmp_path):
    r = render.render(project, "main", cs2_sample, tmp_path / "main.mp4", tmp_path / "w",
                      cache_dir=tmp_path / "cache")
    expected = timeline_length(project["timeline"])
    v, fmt = _stream(r["path"], "video")
    a, _ = _stream(r["path"], "audio")
    assert (v["width"], v["height"]) == (640, 360)
    assert v["codec_name"] == "h264" and v["profile"] == "High" and v["pix_fmt"] == "yuv420p"
    assert v.get("color_primaries") == "bt709" and v.get("color_transfer") == "bt709"
    assert a["codec_name"] == "aac" and int(a["sample_rate"]) == 48000 and a["channels"] == 2
    assert abs(float(fmt["duration"]) - expected) < 0.1, (fmt["duration"], expected)
    # vídeo e áudio do mesmo tamanho (sem "pulo" no fim)
    assert abs(float(v["duration"]) - float(a["duration"])) < 0.06
    # loudness do YouTube: -14 LUFS, pico real <= -1 dBTP
    assert abs(r["loudness"] - (-14.0)) <= 1.0, r
    assert r["true_peak"] <= -0.9, r
    # faststart: o índice (moov) vem antes dos dados (mdat)
    head = open(r["path"], "rb").read(4096)
    assert head.find(b"moov") != -1 and (head.find(b"mdat") == -1 or head.find(b"moov") < head.find(b"mdat"))


def test_short_render_is_vertical_and_in_range(project, cs2_sample, tmp_path):
    short = project["shorts"][0]
    r = render.render(project, short["id"], cs2_sample, tmp_path / "short.mp4", tmp_path / "w2",
                      cache_dir=tmp_path / "cache")
    v, fmt = _stream(r["path"], "video")
    assert (v["width"], v["height"]) == (1080, 1920)
    assert abs(float(fmt["duration"]) - timeline_length(short["clips"])) < 0.1
    assert abs(r["loudness"] - (-14.0)) <= 1.0 and r["true_peak"] <= -0.9, r


@pytest.mark.parametrize("layout", ["blur", "split"])
def test_short_layouts(project, cs2_sample, tmp_path, layout):
    short = {**project["shorts"][0], "id": "layout" + layout, "layout": layout, "clips":
             [{**c, "id": c["id"] + "x"} for c in project["shorts"][0]["clips"]][:2]}
    p = {**project, "shorts": [short]}
    out = render.render_still(p, short["id"], 0.5, cs2_sample, tmp_path / f"{layout}.jpg", tmp_path / "w3",
                              width=540)
    assert out.exists() and out.stat().st_size > 5000


def test_still_matches_timeline(project, cs2_sample, tmp_path):
    out = render.render_still(project, "main", 1.0, cs2_sample, tmp_path / "s.jpg", tmp_path / "w4", width=320)
    info = media.probe(out)
    assert info["width"] == 320


def test_cancel(project, cs2_sample, tmp_path):
    import threading
    ev = threading.Event()
    ev.set()
    with pytest.raises(render.RenderCancelled):
        render.render(project, "main", cs2_sample, tmp_path / "c.mp4", tmp_path / "w5",
                      cache_dir=tmp_path / "cache", cancel=ev)
    assert not (tmp_path / "c.mp4").exists()


def _mean_luma(path, t, tmp_path, name):
    png = tmp_path / f"{name}.gray"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1",
                    "-vf", "scale=64:36,format=gray", "-f", "rawvideo", str(png)], check=True)
    data = png.read_bytes()
    return sum(data) / len(data)


def test_editing_tools_render(project, cs2_sample, tmp_path):
    """Transições, congelar, câmera lenta com ponto de zoom, volume, textos, efeitos e logo juntos."""
    dur = project["source"]["duration"]
    clips = [
        {"start": 1.0, "end": 4.0, "transition": "black", "transition_dur": 0.6},          # abre do preto
        {"start": 8.0, "end": 11.0, "transition": "dissolve", "transition_dur": 0.5, "speed": 0.5, "ramp": 0.15,
         "zoom": 1.4, "zoom_x": 0.2, "zoom_y": 0.3, "volume": 0.5},
        {"start": 11.0, "end": 11.0 + 0.05, "freeze": True, "hold": 1.2, "zoom": 1.15},
        {"start": 11.05, "end": 13.0, "transition": "flash", "mute": True},
        {"start": min(dur - 0.5, 20.0) - 3.0, "end": min(dur - 0.5, 20.0), "transition": "black"},
    ]
    logo = tmp_path / "logo.png"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=200x100", "-frames:v", "1",
                    str(logo)], check=True)
    p = {**project, "timeline": clips, "shorts": [],
         "texts": [{"text": "ACE", "start": 0.5, "end": 3.0, "x": 0.5, "y": 0.3, "size": 0.12, "style": "box",
                    "anim": "pop", "color": "#FFD400"}],
         "sfx_marks": [{"name": "whoosh", "t": 3.0}, {"name": "impact", "t": 6.5, "volume": 1.5}],
         "logo": {"file": "logo.png", "width": 200, "height": 100, "pos": "tr", "size": 0.14, "opacity": 0.9}}
    r = render.render(p, "main", cs2_sample, tmp_path / "tools.mp4", tmp_path / "w", cache_dir=tmp_path / "cache",
                      logo_path=logo)
    expected = timeline_length(render.sanitize_clips(clips, dur))
    # nenhuma transição muda a duração; o quadro congelado soma o tempo dele
    assert expected == pytest.approx(3 + timeline_length([clips[1]]) + 1.2 + 1.95 + 3, abs=0.01)
    v, fmt = _stream(r["path"], "video")
    a, _ = _stream(r["path"], "audio")
    assert r["duration"] == pytest.approx(expected, abs=0.05)
    assert abs(float(fmt["duration"]) - expected) < 0.1
    assert abs(float(v["duration"]) - float(a["duration"])) < 0.06
    assert abs(r["loudness"] - (-14.0)) <= 1.0 and r["true_peak"] <= -0.9, r
    # abre do preto e depois mostra a imagem normal
    assert _mean_luma(r["path"], 0.0, tmp_path, "first") < 20
    assert _mean_luma(r["path"], 2.0, tmp_path, "mid") > 25
    # logo vermelho no canto superior direito
    box = render.logo_box(p, None, v["width"], v["height"])
    crop = tmp_path / "logo.rgb"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "2", "-i", r["path"], "-frames:v", "1", "-vf",
                    f"crop={box['w'] - 8}:{box['h'] - 8}:{box['x'] + 4}:{box['y'] + 4},scale=8:4",
                    "-f", "rawvideo", "-pix_fmt", "rgb24", str(crop)], check=True)
    px = crop.read_bytes()
    red = sum(px[0::3]) / (len(px) / 3)
    green = sum(px[1::3]) / (len(px) / 3)
    assert red > 150 and green < 90, (red, green)
