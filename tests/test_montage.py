"""Emendas suaves, transições novas, mídia importada, áreas escondidas, imagens por cima e narração."""

from __future__ import annotations

import subprocess

import numpy as np
import pytest

from thausem import media, render, transitions
from thausem.retime import FREEZE_SPAN

FF = media.ffmpeg_bin()


def _ff(*args) -> None:
    subprocess.run([FF, "-y", "-v", "error", *map(str, args)], check=True, stdin=subprocess.DEVNULL)


@pytest.fixture(scope="module")
def lib(tmp_path_factory):
    """Gravação de 20 s (metade azul, metade verde, com chiado) e a biblioteca de mídia."""
    d = tmp_path_factory.mktemp("montagem")
    _ff("-f", "lavfi", "-i", "color=c=0x2040C0:s=320x180:r=30:d=10", "-f", "lavfi", "-i", "color=c=0x20A040:s=320x180:r=30:d=10",
        "-f", "lavfi", "-i", "anoisesrc=d=20:c=white:a=0.25:r=48000:seed=3",
        "-filter_complex", "[0][1]concat=n=2:v=1:a=0[v]", "-map", "[v]", "-map", "2:a", "-c:v", "libx264", "-preset",
        "ultrafast", "-crf", "12", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", d / "src.mp4")
    _ff("-f", "lavfi", "-i", "color=c=0xC02020:s=400x400:r=25:d=3", "-f", "lavfi", "-i", "sine=f=500:d=3:r=44100",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", d / "intro.mp4")
    _ff("-f", "lavfi", "-i", "color=c=0xE0E020:s=200x200:d=1", "-frames:v", "1", d / "img.png")
    _ff("-f", "lavfi", "-i", "sine=f=1200:d=1.5:r=48000", d / "voz.wav")
    vi = media.probe(d / "intro.mp4")
    library = [
        {"id": "intro", "name": "Intro", "kind": "video", "file": "intro.mp4", "duration": vi["duration"], "width": 400,
         "height": 400, "has_audio": True, "info": vi},
        {"id": "img", "name": "Capa", "kind": "image", "file": "img.png", "duration": 0, "width": 200, "height": 200,
         "has_audio": False},
        {"id": "voz", "name": "Narração", "kind": "audio", "file": "voz.wav", "duration": 1.5, "has_audio": True},
    ]
    return d, media.probe(d / "src.mp4"), library


EXPORT = {"resolution": "360", "fps": "30", "quality": "rapida", "encoder": "libx264", "fade_out_video": 0}
NO_FX = {"sfx": 0, "fade_in": 0, "fade_out": 0}


def _render(lib, tmp_path, project: dict, name: str = "out.mp4"):
    d, info, library = lib
    p = {"source": info, "library": library, "export": EXPORT, "audio": dict(NO_FX), **project}
    out = tmp_path / name
    r = render.render(p, "main", d / "src.mp4", out, tmp_path / (name + "_w"), media_dir=d, cache_dir=tmp_path / "cache")
    return out, r


def _frames(path) -> int:
    return int(subprocess.run([media.ffprobe_bin(), "-v", "error", "-count_frames", "-select_streams", "v", "-show_entries",
                               "stream=nb_read_frames", "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout)


def _pixel(path, t: float, x: float = 0.5, y: float = 0.5) -> tuple[int, int, int]:
    raw = subprocess.run([FF, "-v", "error", *(["-ss", f"{t:.3f}"] if t else []), "-i", str(path), "-frames:v", "1",
                          "-vf", "scale=64:36:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
    a = np.frombuffer(raw, np.uint8).reshape(36, 64, 3)
    return tuple(int(v) for v in a[min(35, int(y * 36)), min(63, int(x * 64))])


def _audio(path) -> np.ndarray:
    raw = subprocess.run([FF, "-v", "error", "-i", str(path), "-ac", "1", "-ar", "48000", "-f", "f32le", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.float32)


def _rms(a: np.ndarray, t0: float, t1: float) -> float:
    return float(np.sqrt(np.mean(a[int(t0 * 48000):int(t1 * 48000)] ** 2)))


def _clip(a, b, **kw):
    return {"start": a, "end": b, **kw}


# ---------------------------------------------------------------------------
# Transições
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["dissolve", "whip", "push_up", "glitch", "zoom", "pixel"])
def test_transition_keeps_exact_length(lib, tmp_path, kind):
    """A transição nunca muda a duração: nem um quadro a mais ou a menos (senão o som sai de sincronia)."""
    out, _ = _render(lib, tmp_path, {"timeline": [_clip(4, 6), _clip(12, 14, transition=kind, transition_dur=0.5)]})
    assert _frames(out) == 120
    r, g, b = _pixel(out, 1.9)
    assert b > 150 and g < 100                    # antes do corte: azul
    r, g, b = _pixel(out, 2.8)
    assert g > 120 and b < 100                    # depois da transição: verde


def test_dissolve_really_blends(lib, tmp_path):
    out, _ = _render(lib, tmp_path, {"timeline": [_clip(4, 6), _clip(12, 14, transition="dissolve", transition_dur=1.0)]})
    _r, g, b = _pixel(out, 2.5)
    assert 80 < g < 140 and 90 < b < 160          # no meio: metade de cada cena


def test_sound_is_continuous_at_hard_cut(lib, tmp_path):
    """No corte seco o som se mistura: não há buraco nem estalo."""
    tl = [_clip(4, 6), _clip(12, 14)]
    out, _ = _render(lib, tmp_path, {"timeline": tl, "joins": {"style": "suave", "audio": 0.35}})
    a = _audio(out)
    body = _rms(a, 0.8, 1.6)
    dips = [_rms(a, t, t + 0.01) for t in np.arange(1.95, 2.4, 0.01)]
    assert min(dips) > 0.6 * body
    out2, _ = _render(lib, tmp_path, {"timeline": tl, "joins": {"style": "seco", "audio": 0.0}}, "seco.mp4")
    a2 = _audio(out2)
    assert min(_rms(a2, t, t + 0.004) for t in np.arange(1.98, 2.02, 0.002)) < 0.7 * body    # sem mistura, há um buraco


def test_apply_joins_styles():
    clips = [_clip(0, 5, group="a"), _clip(5, 8, group="a"), _clip(10, 14, group="a"), _clip(30, 34, group="b"),
             _clip(200, 205, group="c"), _clip(300, 305, group="d", transition="circle", transition_dur=0.45)]
    n = transitions.apply_joins(clips, "suave", only_auto=True)
    kinds = [c.get("transition", "cut") for c in clips]
    assert kinds == ["cut", "cut", "dissolve", "dissolve", "dissolve", "circle"]     # sem corte de verdade no 2º
    assert clips[2]["transition_dur"] < clips[3]["transition_dur"] < clips[4]["transition_dur"]
    assert n == 3
    transitions.apply_joins(clips, "dinamico", only_auto=True)
    assert clips[3]["transition"] in ("zoom", "whip", "flash") and clips[5]["transition"] == "circle"
    transitions.apply_joins(clips, "seco")
    assert all(c.get("transition", "cut") == "cut" for c in clips)


# ---------------------------------------------------------------------------
# Mídia importada, máscara, imagem, narração, fades
# ---------------------------------------------------------------------------

def test_everything_together(lib, tmp_path):
    tl = [
        {"id": "m1", "media": "intro", "start": 0.5, "end": 2.0},                                  # 0 – 1,5
        _clip(2, 4, transition="dissolve", transition_dur=0.4),                                     # 1,5 – 3,5
        {"id": "m2", "media": "img", "start": 0, "end": 1.0, "transition": "push_left", "transition_dur": 0.3},  # 3,5 – 4,5
        _clip(12, 14, fade_in=0.8, flip="h", sat=0.0),                                             # 4,5 – 6,5
        {"start": 14, "end": 14 + FREEZE_SPAN, "freeze": True, "hold": 1.0, "transition": "whip"},  # 6,5 – 7,5
    ]
    proj = {"timeline": tl,
            "masks": [{"id": "k", "x": 0.0, "y": 0.0, "w": 0.25, "h": 0.25, "kind": "black", "enabled": True}],
            "overlays": [{"id": "o", "media": "img", "start": 2.2, "end": 3.2, "x": 0.8, "y": 0.75, "w": 0.2, "opacity": 1,
                          "anim": "none"}],
            "sfx_marks": [{"id": "n", "media": "voz", "t": 5.0, "volume": 1.0, "voice": True}]}
    out, r = _render(lib, tmp_path, proj)
    assert _frames(out) == 225 and r["duration"] == pytest.approx(7.5, abs=0.05)
    R, G, B = _pixel(out, 0.7)
    assert R > 150 and G < 80                                  # intro vermelha
    assert _pixel(out, 2.8, 0.05, 0.05) < (40, 40, 40)         # canto tampado na gravação
    assert _pixel(out, 0.7, 0.5, 0.05)[0] > 60                 # a máscara não vale para a intro
    R, G, B = _pixel(out, 2.7, 0.8, 0.75)
    assert R > 170 and G > 170 and B < 110                     # imagem amarela por cima
    R, G, B = _pixel(out, 3.35, 0.8, 0.75)
    assert B > 130 and R < 100                                 # ... e já saiu
    assert _pixel(out, 4.2)[0] > 170                           # imagem na sequência
    R, G, B = _pixel(out, 5.5)
    assert max(R, G, B) - min(R, G, B) < 16                    # clipe em preto e branco
    a = _audio(out)
    assert abs(len(a) / 48000 - 7.5) < 0.05

    def tone(t0, t1, f):
        x = a[int(t0 * 48000):int(t1 * 48000)]
        sp = np.abs(np.fft.rfft(x * np.hanning(len(x))))
        k = int(f * len(x) / 48000)
        return sp[k - 3:k + 4].max() / (np.median(sp) + 1e-9)
    assert tone(5.2, 6.2, 1200) > 30 and tone(2.2, 3.2, 1200) < 12      # narração só onde foi posta
    assert tone(0.2, 1.2, 500) > 30                                     # som da intro


def test_still_matches_transition(lib, tmp_path):
    d, info, library = lib
    p = {"source": info, "library": library, "export": EXPORT, "audio": NO_FX,
         "timeline": [_clip(4, 6), _clip(12, 14, transition="wipe_right", transition_dur=1.0),
                      {"media": "img", "start": 0, "end": 2, "transition": "push_up", "transition_dur": 1.0}]}
    j = render.render_still(p, "main", 2.5, d / "src.mp4", tmp_path / "a.jpg", tmp_path / "w1", media_dir=d)
    left, right = _pixel(j, 0, 0.05), _pixel(j, 0, 0.95)
    assert left[1] > 120 and left[2] < 100 and right[2] > 130       # cortina: verde de um lado, azul do outro
    j = render.render_still(p, "main", 4.5, d / "src.mp4", tmp_path / "b.jpg", tmp_path / "w2", media_dir=d)
    top, bottom = _pixel(j, 0, 0.5, 0.05), _pixel(j, 0, 0.5, 0.95)
    assert top[1] > 110 and bottom[0] > 120                          # verde saindo por cima, imagem entrando
    j = render.render_still(p, "main", 4.99, d / "src.mp4", tmp_path / "c.jpg", tmp_path / "w3", media_dir=d)
    assert j.exists()


def test_deleted_media_is_skipped(lib, tmp_path):
    out, _ = _render(lib, tmp_path, {"timeline": [{"media": "sumiu", "start": 0, "end": 2}, _clip(2, 4)]})
    assert _frames(out) == 60


def test_new_cuts_follow_the_join_style():
    clip = lambda i, a, b, **k: {"id": i, "start": a, "end": b, "speed": 1, "enabled": True, "group": i, **k}
    clips = [clip("a", 0, 5), clip("b", 5, 9), clip("c", 20, 25), clip("d", 40, 45)]
    before = transitions.joint_keys(clips)
    # "a" e "b" seguem sem corte; os cortes secos que já existiam ficam como estão.
    assert transitions.smooth_new(clips, before, "suave") == 0
    # Dividir "b" não é um corte novo, nem muda o corte seco que vinha depois dele.
    split = [clips[0], clip("b", 5, 7), clip("b2", 7, 9), *clips[2:]]
    assert transitions.smooth_new(split, before, "suave") == 0
    # Apagar "c" junta "b" com "d": a emenda nova é suave, e marcada como automática.
    left = [dict(c) for c in (clips[0], clips[1], clips[3])]
    assert transitions.smooth_new(left, before, "suave") == 1
    assert left[2]["transition"] == "dissolve" and left[2]["tr_auto"] is True
    assert "transition" not in left[1]
    # No estilo seco, continua corte direto.
    left = [dict(c) for c in (clips[0], clips[1], clips[3])]
    assert transitions.smooth_new(left, before, "seco") == 0 and "transition" not in left[2]
