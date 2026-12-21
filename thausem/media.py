"""Acesso a mídia via FFmpeg/FFprobe (sem dependências nativas extras)."""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Iterator

import numpy as np


class MediaError(RuntimeError):
    pass


def ffmpeg_bin() -> str:
    return os.environ.get("THAUSEM_FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"


def ffprobe_bin() -> str:
    return os.environ.get("THAUSEM_FFPROBE") or shutil.which("ffprobe") or "ffprobe"


def _parse_rate(rate: str | None) -> float:
    if not rate or rate in ("0/0", "N/A"):
        return 0.0
    if "/" in rate:
        num, den = rate.split("/", 1)
        try:
            return float(num) / float(den) if float(den) else 0.0
        except ValueError:
            return 0.0
    try:
        return float(rate)
    except ValueError:
        return 0.0


def probe(path: str | Path) -> dict:
    """Informações básicas do arquivo."""
    cmd = [
        ffprobe_bin(), "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise MediaError(f"ffprobe falhou: {proc.stderr.strip()}")
    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if video is None:
        raise MediaError("O arquivo não tem trilha de vídeo.")
    duration = float(data.get("format", {}).get("duration") or video.get("duration") or 0)
    fps = _parse_rate(video.get("avg_frame_rate")) or _parse_rate(video.get("r_frame_rate")) or 30.0
    width, height = int(video.get("width", 0)), int(video.get("height", 0))
    rotation = 0
    for sd in video.get("side_data_list", []) or []:
        if "rotation" in sd:
            rotation = int(sd["rotation"])
    if abs(rotation) in (90, 270):
        width, height = height, width
    return {
        "duration": duration,
        "width": width,
        "height": height,
        "fps": round(fps, 3),
        "vcodec": video.get("codec_name"),
        "pix_fmt": video.get("pix_fmt"),
        "has_audio": audio is not None,
        "acodec": audio.get("codec_name") if audio else None,
        "container": data.get("format", {}).get("format_name", ""),
    }


def read_audio(path: str | Path, sample_rate: int = 16000) -> np.ndarray:
    """Áudio mono float32 em `sample_rate` Hz."""
    cmd = [
        ffmpeg_bin(), "-v", "error", "-i", str(path), "-vn", "-ac", "1",
        "-ar", str(sample_rate), "-f", "f32le", "pipe:1",
    ]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        raise MediaError(f"Falha ao ler áudio: {proc.stderr.decode(errors='ignore')[-500:]}")
    return np.frombuffer(proc.stdout, dtype=np.float32)


def iter_frames(path: str | Path, fps: float, width: int, height: int) -> Iterator[np.ndarray]:
    """Gera quadros RGB pequenos (height, width, 3) amostrados a `fps`."""
    cmd = [
        ffmpeg_bin(), "-v", "error", "-hwaccel", "auto", "-i", str(path), "-an", "-sn",
        "-vf", f"fps={fps},scale={width}:{height}:flags=area",
        "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1",
    ]
    frame_bytes = width * height * 3
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        assert proc.stdout is not None
        while True:
            buf = proc.stdout.read(frame_bytes)
            if len(buf) < frame_bytes:
                break
            yield np.frombuffer(buf, dtype=np.uint8).reshape(height, width, 3)
    finally:
        if proc.stdout:
            proc.stdout.close()
        proc.wait()


def needs_proxy(info: dict) -> bool:
    """Navegadores tocam bem H.264/VP9/AV1 em MP4/WebM. O resto ganha um proxy."""
    ok_codecs = {"h264", "vp8", "vp9", "av1"}
    container = info.get("container", "")
    ok_container = any(c in container for c in ("mp4", "mov", "webm", "matroska"))
    ok_pix = info.get("pix_fmt") in (None, "yuv420p", "yuvj420p")
    ok_audio = info.get("acodec") in (None, "aac", "mp3", "opus", "vorbis")
    return not (info.get("vcodec") in ok_codecs and ok_container and ok_pix and ok_audio)


def make_proxy(src: str | Path, dst: str | Path, height: int = 540) -> None:
    """Gera uma cópia leve para pré-visualização no navegador."""
    cmd = [
        ffmpeg_bin(), "-y", "-v", "error", "-i", str(src),
        "-vf", f"scale=-2:{height}", "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "26", "-pix_fmt", "yuv420p", "-g", "30",
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(dst),
    ]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0:
        raise MediaError(f"Falha ao gerar proxy: {proc.stderr.decode(errors='ignore')[-500:]}")


def find_font() -> str | None:
    """Uma fonte em negrito para os textos (gancho/título) dos cortes."""
    env = os.environ.get("THAUSEM_FONT")
    if env and Path(env).exists():
        return env
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        "/Library/Fonts/Arial Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/impact.ttf",
    ]
    for c in candidates:
        if Path(c).exists():
            return c
    return None


def ffmpeg_path_escape(path: str) -> str:
    """Escapa um caminho para uso dentro de uma opção de filtro do FFmpeg."""
    p = path.replace("\\", "/")
    if platform.system() == "Windows" or (len(p) > 1 and p[1] == ":"):
        p = p.replace(":", "\\:")
    return p.replace("'", "\\'")
