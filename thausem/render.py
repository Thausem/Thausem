"""Renderização do projeto com FFmpeg.

Duas etapas:
 1. Cada clipe habilitado vira um segmento já no tamanho final, com
    velocidade, zoom, enquadramento (16:9 ou 9:16), correção de cor e texto.
 2. Os segmentos são concatenados (vídeo copiado, sem perda) e o áudio passa
    pela cadeia global: volume, filtro passa-alta, compressor, música com
    ducking, normalização de loudness (LUFS) e fades.
"""

from __future__ import annotations

import math
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path
from typing import Callable

from . import media
from .profiles import PLATFORMS

ProgressFn = Callable[[float, str], None]

QUALITY = {
    "rapida": {"preset": "veryfast", "crf": 23},
    "alta": {"preset": "fast", "crf": 19},
    "maxima": {"preset": "slow", "crf": 17},
}


class RenderError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def output_fps(project: dict) -> int:
    fps = int(project.get("export", {}).get("fps") or 0)
    if fps > 0:
        return fps
    src = float(project["source"].get("fps") or 30)
    return int(min(60, max(24, round(src))))


def canvas_for(project: dict, target: str) -> tuple[int, int]:
    if target == "main":
        res = int(project.get("export", {}).get("resolution", 1080))
        h = max(360, res)
        w = int(round(h * 16 / 9 / 2)) * 2
        return w, h
    plat = PLATFORMS.get(target, PLATFORMS["tiktok"])
    return plat["width"], plat["height"]


def clean_text(text: str) -> str:
    """drawtext não desenha emoji com fontes comuns: remove símbolos."""
    out = []
    for ch in text:
        cat = unicodedata.category(ch)
        if ord(ch) >= 0x2190 and cat.startswith("S") or cat in ("Cs", "Co", "Mn") and ord(ch) > 0x2000:
            continue
        if 0xFE00 <= ord(ch) <= 0xFE0F or ord(ch) == 0x200D:
            continue
        out.append(ch)
    return re.sub(r"\s+", " ", "".join(out)).strip()


def wrap(text: str, width: int) -> str:
    words, lines, cur = text.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return "\n".join(lines)


def atempo_chain(speed: float) -> list[str]:
    chain = []
    s = speed
    while s < 0.5:
        chain.append("atempo=0.5")
        s /= 0.5
    while s > 2.0:
        chain.append("atempo=2.0")
        s /= 2.0
    if abs(s - 1.0) > 1e-3:
        chain.append(f"atempo={s:.4f}")
    return chain


def color_filters(color: dict) -> list[str]:
    f = []
    b = float(color.get("brightness", 0))
    c = float(color.get("contrast", 1))
    s = float(color.get("saturation", 1))
    g = float(color.get("gamma", 1))
    if abs(b) > 1e-3 or abs(c - 1) > 1e-3 or abs(s - 1) > 1e-3 or abs(g - 1) > 1e-3:
        f.append(f"eq=brightness={b:.3f}:contrast={c:.3f}:saturation={s:.3f}:gamma={g:.3f}")
    v = float(color.get("vibrance", 0))
    if abs(v) > 1e-3:
        f.append(f"vibrance=intensity={v:.3f}")
    w = float(color.get("warmth", 0))
    if abs(w) > 1e-3:
        k = max(-1.0, min(1.0, w))
        f.append(f"colorbalance=rm={k * 0.5:.3f}:gm={k * 0.1:.3f}:bm={-k * 0.5:.3f}:"
                 f"rh={k * 0.25:.3f}:bh={-k * 0.25:.3f}")
    sh = float(color.get("sharpen", 0))
    if sh > 1e-3:
        f.append(f"unsharp=5:5:{min(2.0, sh):.3f}:5:5:0")
    return f


# ---------------------------------------------------------------------------
# Etapa 1: segmentos
# ---------------------------------------------------------------------------

def segment_filter(clip: dict, project: dict, target: str, short: dict | None,
                   W: int, H: int, fps: int, text_opts: dict | None,
                   audio_label: str = "0:a") -> str:
    speed = max(0.1, float(clip.get("speed", 1.0)))
    zoom = max(1.0, float(clip.get("zoom", 1.0)))
    v: list[str] = ["setpts=PTS-STARTPTS"]
    if abs(speed - 1.0) > 1e-3:
        v.append(f"setpts=PTS/{speed:.4f}")
    if zoom > 1.001:
        v.append(f"crop=trunc(iw/{zoom:.4f}/2)*2:trunc(ih/{zoom:.4f}/2)*2")
    v += color_filters(project.get("color", {}))

    chain_v: str
    if target == "main":
        v += [f"scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos",
              f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black", "setsar=1"]
        chain_v = "[0:v]" + ",".join(v)
    else:
        assert short is not None
        cx = min(1.0, max(0.0, float(short.get("crop_x", 0.5))))
        cz = max(1.0, float(short.get("crop_zoom", 1.0)))
        if short.get("layout", "crop") == "blur":
            fg_w = int(round(W * cz / 2)) * 2
            chain_v = (
                "[0:v]" + ",".join(v) + ",split=2[bgsrc][fgsrc];"
                f"[bgsrc]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                f"boxblur=24:2,eq=brightness=-0.08[bg];"
                f"[fgsrc]scale={fg_w}:-2:flags=lanczos,crop='min(iw,{W})':ih:(iw-ow)*{cx:.4f}:0[fg];"
                f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1"
            )
        else:
            v += [
                f"crop='trunc(min(iw,ih*{W}/{H})/{cz:.4f}/2)*2':'trunc(min(iw,ih*{W}/{H})/{cz:.4f}*{H}/{W}/2)*2'"
                f":'(iw-ow)*{cx:.4f}':'(ih-oh)/2'",
                f"scale={W}:{H}:flags=lanczos", "setsar=1",
            ]
            chain_v = "[0:v]" + ",".join(v)
    tail = [f"fps={fps}", "format=yuv420p"]
    if text_opts:
        tail.append(text_opts["filter"])
    chain_v += "," + ",".join(tail) + "[v]"

    seg_len = (clip["end"] - clip["start"]) / speed
    a = ["asetpts=PTS-STARTPTS", *atempo_chain(speed),
         "aresample=48000", "aformat=sample_fmts=fltp:channel_layouts=stereo",
         "afade=t=in:d=0.012", f"afade=t=out:st={max(0.0, seg_len - 0.012):.3f}:d=0.012", "apad"]
    chain_a = f"[{audio_label}]" + ",".join(a) + "[a]"
    return chain_v + ";" + chain_a


def _text_filter(short: dict, W: int, H: int, offset: float, workdir: Path, idx: int) -> dict | None:
    text = clean_text(short.get("hook_text") or "")
    secs = float(short.get("hook_seconds", 2.5))
    if not text or offset >= secs:
        return None
    font = media.find_font()
    if not font:
        return None
    plat = PLATFORMS.get(short.get("platform", "tiktok"), {})
    txt = workdir / f"hook_{idx}.txt"
    txt.write_text(wrap(text.upper(), 16), encoding="utf-8")
    size = int(W * 0.085)
    y = int(H * (plat.get("safe_top", 0.1) + 0.05))
    flt = (
        f"drawtext=fontfile='{media.ffmpeg_path_escape(font)}':textfile='{media.ffmpeg_path_escape(str(txt))}'"
        f":fontsize={size}:fontcolor=white:borderw={max(3, size // 12)}:bordercolor=black"
        f":line_spacing={size // 6}:x=(w-text_w)/2:y={y}"
        f":enable='lt(t,{secs - offset:.3f})'"
    )
    return {"filter": flt}


def run_ffmpeg(cmd: list[str], total: float | None = None,
               progress: Callable[[float], None] | None = None) -> None:
    cmd = cmd[:1] + ["-hide_banner", "-nostdin", "-progress", "pipe:1", "-nostats"] + cmd[1:]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="ignore")
    assert proc.stdout is not None
    for line in proc.stdout:
        if progress and total and line.startswith("out_time_us="):
            try:
                us = int(line.split("=", 1)[1])
                progress(min(1.0, us / 1e6 / total))
            except ValueError:
                pass
    err = proc.stderr.read() if proc.stderr else ""
    if proc.wait() != 0:
        raise RenderError(err[-2000:])


def measure_loudness(input_args: list[str], mix: str, duration: float) -> float | None:
    """Loudness integrado (LUFS) da cadeia `mix` via filtro ebur128."""
    cmd = input_args + ["-filter_complex", mix + ",ebur128=framelog=quiet[a]", "-map", "[a]",
                        "-t", f"{duration:.3f}", "-f", "null", "-"]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", proc.stderr)
    if proc.returncode != 0 or not m:
        return None
    val = float(m[-1])
    return None if val <= -69 else val


def render(project: dict, target: str, source_path: str | Path, out_path: str | Path,
           workdir: str | Path, short_id: str | None = None,
           music_path: str | Path | None = None, progress: ProgressFn | None = None) -> Path:
    """Renderiza o vídeo principal (`target="main"`) ou um corte vertical."""
    workdir = Path(workdir)
    if workdir.exists():
        shutil.rmtree(workdir)
    workdir.mkdir(parents=True)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    short = None
    if target == "main":
        clips = [c for c in project.get("timeline", []) if c.get("enabled", True)]
        canvas_target = "main"
    else:
        short = next((s for s in project.get("shorts", []) if s["id"] == short_id), None)
        if short is None:
            raise RenderError("Corte não encontrado.")
        clips = [c for c in short.get("clips", []) if c.get("enabled", True)]
        canvas_target = short.get("platform", "tiktok")
    clips = [c for c in clips if c["end"] - c["start"] > 0.05]
    if not clips:
        raise RenderError("Nenhum clipe habilitado para renderizar.")

    W, H = canvas_for(project, canvas_target)
    fps = output_fps(project)
    q = QUALITY.get(project.get("export", {}).get("quality", "alta"), QUALITY["alta"])
    has_audio = bool(project["source"].get("has_audio"))
    src_dur = float(project["source"]["duration"])

    total_out = sum((c["end"] - c["start"]) / max(0.1, c.get("speed", 1.0)) for c in clips)
    seg_weight = 0.85
    done = 0.0
    seg_files: list[Path] = []
    offset = 0.0
    for i, clip in enumerate(clips):
        start = max(0.0, min(src_dur, float(clip["start"])))
        end = max(start + 0.05, min(src_dur, float(clip["end"])))
        speed = max(0.1, float(clip.get("speed", 1.0)))
        in_len = end - start
        frames = max(1, int(round(in_len / speed * fps)))
        out_len = frames / fps
        text = _text_filter(short, W, H, offset, workdir, i) if short else None
        seg = workdir / f"seg_{i:04d}.mkv"
        cmd = [media.ffmpeg_bin(), "-y", "-ss", f"{start:.3f}", "-t", f"{in_len:.3f}", "-i", str(source_path)]
        if not has_audio:
            cmd += ["-f", "lavfi", "-t", f"{in_len:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        fc = segment_filter(clip, project, target, short, W, H, fps, text,
                            "0:a" if has_audio else "1:a")
        cmd += [
            "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{out_len:.4f}",
            "-c:v", "libx264", "-preset", q["preset"], "-crf", str(q["crf"]),
            "-profile:v", "high", "-pix_fmt", "yuv420p", "-g", str(fps * 2),
            "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2", str(seg),
        ]
        base = done

        def seg_prog(f: float, base=base, out_len=out_len) -> None:
            if progress:
                progress(seg_weight * (base + f * out_len) / total_out,
                         f"Renderizando clipe {i + 1}/{len(clips)}")

        run_ffmpeg(cmd, out_len, seg_prog)
        seg_files.append(seg)
        done += out_len
        offset += out_len

    # Etapa 2: concatenação + áudio global
    lst = workdir / "list.txt"
    lst.write_text("".join(f"file '{p.as_posix()}'\n" for p in seg_files), encoding="utf-8")
    au = project.get("audio", {})
    loud = float(au.get("loudness", PLATFORMS.get(canvas_target, {}).get("loudness", -14)))
    game = [f"volume={float(au.get('game_volume', 1.0)):.3f}"]
    if float(au.get("highpass", 0)) > 0:
        game.append(f"highpass=f={float(au['highpass']):.0f}")
    comp = float(au.get("compressor", 0))
    if comp > 0:
        ratio = 1 + 2.5 * comp
        game.append(f"acompressor=threshold=0.125:ratio={ratio:.2f}:attack=5:release=120:makeup=1.5")

    cmd = [media.ffmpeg_bin(), "-y", "-f", "concat", "-safe", "0", "-i", str(lst)]
    music = Path(music_path) if music_path else None
    use_music = music is not None and music.exists() and float(au.get("music_volume", 0)) > 0
    if use_music:
        cmd += ["-stream_loop", "-1", "-i", str(music)]
    fade = float(au.get("fade", 0.6))
    if use_music:
        mv = float(au.get("music_volume", 0.25))
        duck = float(au.get("ducking", 1.0))
        mix = f"[0:a]{','.join(game)},asplit=2[g1][g2];"
        mix += f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume={mv:.3f},atrim=duration={done:.3f}[m];"
        if duck > 0:
            mix += (f"[m][g2]sidechaincompress=threshold=0.05:ratio={2 + 6 * duck:.1f}:attack=20:release=400[md];"
                    f"[g1][md]amix=inputs=2:duration=first:normalize=0")
        else:
            mix += "[g2]anullsink;[g1][m]amix=inputs=2:duration=first:normalize=0"
    else:
        mix = f"[0:a]{','.join(game)}"

    # Passada 1: mede o loudness integrado da mixagem.
    if progress:
        progress(seg_weight, "Medindo loudness")
    measured = measure_loudness(cmd, mix, done)
    gain = 0.0 if measured is None else max(-30.0, min(30.0, loud - measured))
    # Passada 2: ganho até o alvo + limitador de pico (-1,5 dBTP).
    post = [f"volume={gain:.2f}dB", "alimiter=limit=0.84:attack=3:release=60:level=0", "aresample=48000"]
    if fade > 0 and done > 2 * fade:
        post += [f"afade=t=in:d={fade:.2f}", f"afade=t=out:st={done - fade:.3f}:d={fade:.2f}"]
    fc = mix + "," + ",".join(post) + "[a]"
    cmd += [
        "-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-c:v", "copy",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-t", f"{done:.3f}",
        "-movflags", "+faststart", str(out_path),
    ]

    def fin_prog(f: float) -> None:
        if progress:
            progress(seg_weight + (1 - seg_weight) * f, "Mixando áudio e finalizando")

    run_ffmpeg(cmd, done, fin_prog)
    shutil.rmtree(workdir, ignore_errors=True)
    if progress:
        progress(1.0, "Pronto")
    return out_path
