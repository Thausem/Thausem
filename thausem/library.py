"""Biblioteca de mídia do projeto: intro, encerramento, imagens, sons e narração.

Tudo o que entra é conferido e convertido para um formato que o navegador toca
e o FFmpeg lê igual em qualquer sistema: imagem vira PNG, som vira M4A e vídeo
ganha uma cópia leve para a prévia (a exportação usa o arquivo original).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from . import media

VIDEO_EXT = {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v", ".ts", ".wmv", ".flv"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".weba"}
MAX_ITEMS = 60
MAX_VIDEO_S = 30 * 60.0


class LibraryError(ValueError):
    pass


def kind_of(name: str, voice: bool = False) -> str | None:
    ext = Path(name).suffix.lower()
    if voice:
        return "audio"
    return "image" if ext in IMAGE_EXT else "audio" if ext in AUDIO_EXT else "video" if ext in VIDEO_EXT else None


def _ff(args: list[str], what: str, timeout: float = 900) -> None:
    proc = subprocess.run([media.ffmpeg_bin(), "-y", "-v", "error", *args], capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, encoding="utf-8", errors="ignore", timeout=timeout)
    if proc.returncode != 0:
        raise LibraryError(f"Não consegui ler {what}: {(proc.stderr or '').strip()[-200:]}")


def _duration(path: Path) -> float:
    out = subprocess.run([media.ffprobe_bin(), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, encoding="utf-8", errors="ignore").stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


def ingest(src: Path, d: Path, mid: str, name: str, kind: str) -> dict:
    """Converte `src` (arquivo temporário) para a pasta `d` e devolve o item da biblioteca."""
    item = {"id": mid, "name": name[:80], "kind": kind, "duration": 0.0, "width": 0, "height": 0, "has_audio": False}
    if kind == "image":
        dst = d / f"{mid}.png"
        _ff(["-i", str(src), "-vf", "scale='min(2560,iw)':'min(2560,ih)':force_original_aspect_ratio=decrease:flags=lanczos,"
             "format=rgba", "-frames:v", "1", str(dst)], "a imagem", 60)
        out = subprocess.run([media.ffprobe_bin(), "-v", "error", "-select_streams", "v:0", "-show_entries",
                              "stream=width,height", "-of", "csv=p=0:s=x", str(dst)], capture_output=True, text=True).stdout
        w, h = (int(x) for x in out.strip().split("x")[:2])
        return {**item, "file": dst.name, "width": w, "height": h}
    if kind == "audio":
        dst = d / f"{mid}.m4a"
        _ff(["-i", str(src), "-vn", "-map", "0:a:0", "-ac", "2", "-ar", "48000", "-c:a", "aac", "-b:a", "192k", str(dst)], "o som")
        dur = _duration(dst)
        if dur < 0.05:
            raise LibraryError("O arquivo de som está vazio.")
        return {**item, "file": dst.name, "duration": round(dur, 3), "has_audio": True}
    info = media.probe(src)
    if info["duration"] > MAX_VIDEO_S:
        raise LibraryError("Vídeos da biblioteca podem ter até 30 minutos.")
    dst = d / f"{mid}{src.suffix.lower()}"
    src.replace(dst)
    try:
        media.make_proxy(dst, d / f"{mid}_previa.mp4", info, 540)
        _ff(["-ss", f"{min(1.0, info['duration'] / 3):.2f}", "-i", str(dst), "-frames:v", "1", "-vf",
             "scale=320:-2", "-q:v", "4", str(d / f"{mid}.jpg")], "o vídeo", 60)
    except (media.MediaError, LibraryError) as exc:
        remove_files(d, mid)
        raise LibraryError(f"Não consegui preparar o vídeo: {str(exc)[-200:]}") from exc
    return {**item, "file": dst.name, "preview": f"{mid}_previa.mp4", "thumb": f"{mid}.jpg",
            "duration": round(info["duration"], 3), "width": info["width"], "height": info["height"],
            "has_audio": bool(info.get("has_audio")), "info": {k: v for k, v in info.items() if k != "size"}}


def remove_files(d: Path, mid: str) -> None:
    for f in (*d.glob(f"{mid}.*"), *d.glob(f"{mid}_*")):
        f.unlink(missing_ok=True)


def strip_refs(p: dict, mid: str) -> int:
    """Tira do projeto tudo o que usava a mídia apagada. Devolve quantos itens saíram."""
    n = 0

    def keep(items: list | None) -> list:
        nonlocal n
        out = [x for x in items or [] if x.get("media") != mid]
        n += len(items or []) - len(out)
        return out
    for owner, clips in [(p, "timeline"), *((s, "clips") for s in p.get("shorts") or [])]:
        for k in (clips, "overlays", "sfx_marks"):
            if owner.get(k):
                owner[k] = keep(owner[k])
    return n
