"""Acesso a mídia via FFmpeg/FFprobe (sem dependências nativas extras)."""

from __future__ import annotations

import functools
import json
import math
import os
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Callable
from typing import Iterator

import numpy as np

ASSETS = Path(__file__).parent / "assets"
FONTS_DIR = ASSETS / "fonts"
DISPLAY_FONT = FONTS_DIR / "Anton-Regular.ttf"
DISPLAY_FONT_NAME = "Anton"


class MediaError(RuntimeError):
    pass


def ffmpeg_bin() -> str:
    return os.environ.get("THAUSEM_FFMPEG") or shutil.which("ffmpeg") or "ffmpeg"


def ffprobe_bin() -> str:
    return os.environ.get("THAUSEM_FFPROBE") or shutil.which("ffprobe") or "ffprobe"


def hwaccel_args() -> list[str]:
    """Decodificação por hardware só quando pedida (THAUSEM_HWACCEL=auto/cuda/d3d11va...).

    Com alguns drivers (principalmente no Windows) o `-hwaccel auto` trava ou
    enche o log de erros; a decodificação na CPU é sempre segura."""
    v = (os.environ.get("THAUSEM_HWACCEL") or "").strip().lower()
    return ["-hwaccel", v] if v and v not in ("0", "off", "no", "none") else []


class Drain:
    """Lê o stderr de um processo numa thread, guardando só o fim.

    Sem isso, um vídeo que gera muitos avisos enche o buffer do pipe (no
    Windows são poucos KB), o FFmpeg para de escrever o vídeo e quem está
    lendo o stdout espera para sempre."""

    def __init__(self, stream, keep: int = 200):
        self.lines: list[str] = []
        self.keep = keep
        self._t = threading.Thread(target=self._run, args=(stream,), daemon=True)
        self._t.start()

    def _run(self, stream) -> None:
        for raw in iter(stream.readline, b""):
            self.lines.append(raw.decode("utf-8", errors="ignore") if isinstance(raw, bytes) else raw)
            if len(self.lines) > self.keep * 2:
                del self.lines[: self.keep]

    def text(self, timeout: float = 2.0) -> str:
        self._t.join(timeout)
        return "".join(self.lines[-self.keep:])


def run(cmd: list[str], what: str = "FFmpeg", total: float | None = None,
        progress: Callable[[float], None] | None = None) -> None:
    """Roda o FFmpeg; com `total` e `progress`, informa o andamento (0..1)."""
    if progress is None or not total:
        proc = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL)
        if proc.returncode != 0:
            raise MediaError(f"{what} falhou: {proc.stderr.decode(errors='ignore')[-800:]}")
        return
    cmd = cmd[:1] + ["-nostdin", "-progress", "pipe:1", "-nostats"] + cmd[1:]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
    err = Drain(proc.stderr)
    assert proc.stdout is not None
    for raw in iter(proc.stdout.readline, b""):
        if raw.startswith(b"out_time_us="):
            try:
                progress(min(1.0, max(0.0, int(raw.split(b"=", 1)[1]) / 1e6 / total)))
            except ValueError:
                pass
    if proc.wait() != 0:
        raise MediaError(f"{what} falhou: {err.text()[-800:]}")


# ---------------------------------------------------------------------------
# Probe
# ---------------------------------------------------------------------------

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


# Taxas usuais e sua forma exata (evita quadro duplicado ao arredondar 59,94 -> 60).
_STD_RATES = [
    (23.976, "24000/1001"), (24.0, "24"), (25.0, "25"), (29.97, "30000/1001"), (30.0, "30"),
    (48.0, "48"), (50.0, "50"), (59.94, "60000/1001"), (60.0, "60"),
]


def output_rate(fps: float, cap: float = 60.0) -> tuple[str, float]:
    """Taxa de quadros de saída exata (racional) a partir da taxa medida."""
    if not fps or fps <= 0:
        return "30", 30.0
    if fps > cap + 0.5:
        # 120/144/240 fps: entrega em 60 (ou no teto pedido).
        fps = cap
    best = min(_STD_RATES, key=lambda r: abs(r[0] - fps))
    if abs(best[0] - fps) < 0.6:
        return best[1], _parse_rate(best[1])
    return f"{round(fps)}", float(round(fps))


_GENERIC_HANDLERS = {"soundhandler", "sound media handler", "core media audio", "audiohandler",
                     "isomedia file produced by google", "gpac isom audio handler", ""}


def _track_title(tags: dict, i: int) -> str:
    t = (tags.get("title") or "").strip()
    if t:
        return t[:60]
    h = (tags.get("handler_name") or "").strip()
    if h.lower() not in _GENERIC_HANDLERS and "handler" not in h.lower():
        return h[:60]
    return f"Faixa {i + 1}"


def probe(path: str | Path) -> dict:
    """Informações do arquivo: vídeo, faixas de áudio e cor."""
    cmd = [ffprobe_bin(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore",
                          stdin=subprocess.DEVNULL)
    if proc.returncode != 0:
        raise MediaError(f"Não foi possível ler o arquivo: {proc.stderr.strip()[:300]}")
    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), None)
    if video is None:
        raise MediaError("O arquivo não tem trilha de vídeo.")
    audios = [s for s in streams if s.get("codec_type") == "audio"]
    duration = float(data.get("format", {}).get("duration") or video.get("duration") or 0)
    if duration <= 0:
        raise MediaError("Não foi possível descobrir a duração do vídeo.")
    r_rate = _parse_rate(video.get("r_frame_rate"))
    avg_rate = _parse_rate(video.get("avg_frame_rate"))
    fps = avg_rate if 0 < avg_rate <= 480 else r_rate
    if not fps or fps > 480:
        fps = 30.0
    width, height = int(video.get("width", 0)), int(video.get("height", 0))
    rotation = 0
    for sd in video.get("side_data_list", []) or []:
        if "rotation" in sd:
            rotation = int(sd["rotation"])
    if abs(rotation) in (90, 270):
        width, height = height, width
    sar = video.get("sample_aspect_ratio", "1:1")
    if sar and ":" in sar and sar not in ("0:1", "1:1"):
        num, den = (float(x) for x in sar.split(":"))
        if num > 0 and den > 0:
            width = int(round(width * num / den / 2)) * 2
    transfer = video.get("color_transfer") or ""
    tracks = []
    for i, a in enumerate(audios):
        tags = a.get("tags", {}) or {}
        tracks.append({
            "index": i,
            "channels": int(a.get("channels") or 2),
            "layout": a.get("channel_layout") or "",
            "codec": a.get("codec_name"),
            "title": _track_title(tags, i),
            "language": tags.get("language") or "",
        })
    pix = video.get("pix_fmt") or ""
    return {
        "duration": duration,
        "width": width,
        "height": height,
        "fps": round(fps, 3),
        "vfr": bool(r_rate and avg_rate and abs(r_rate - avg_rate) > 0.5),
        "vcodec": video.get("codec_name"),
        "pix_fmt": pix,
        "bit_depth": 10 if "10" in pix or "p010" in pix else 8,
        "color_space": video.get("color_space") or "",
        "color_transfer": transfer,
        "color_primaries": video.get("color_primaries") or "",
        "color_range": video.get("color_range") or "",
        "hdr": transfer in ("smpte2084", "arib-std-b67"),
        "has_audio": bool(audios),
        "audio_tracks": tracks,
        "acodec": audios[0].get("codec_name") if audios else None,
        "container": data.get("format", {}).get("format_name", ""),
        "size": int(data.get("format", {}).get("size") or 0),
    }


def input_matrix(info: dict) -> str:
    """Matriz de cor da origem (arquivos sem tag: HD = BT.709, SD = BT.601)."""
    cs = (info.get("color_space") or "").lower()
    if cs in ("bt709",):
        return "bt709"
    if cs in ("smpte170m", "bt470bg", "bt601"):
        return "bt601"
    if cs.startswith("bt2020"):
        return "bt2020"
    return "bt709" if int(info.get("height") or 0) >= 720 else "bt601"


def input_range(info: dict) -> str:
    return "full" if (info.get("color_range") or "").lower() in ("pc", "jpeg", "full") else "tv"


def tonemap_filter() -> str:
    """HDR (PQ/HLG) -> SDR BT.709 (Hable)."""
    return ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
            "tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p")


# ---------------------------------------------------------------------------
# Leitura de áudio e quadros
# ---------------------------------------------------------------------------

def read_audio(path: str | Path, sample_rate: int = 16000, track: int = 0, channels: int = 1,
               start: float | None = None, duration: float | None = None) -> np.ndarray:
    """Áudio float32 (n,) se mono ou (n, canais)."""
    cmd = [ffmpeg_bin(), "-v", "error"]
    if start is not None:
        cmd += ["-ss", f"{max(0.0, start):.3f}"]
    if duration is not None:
        cmd += ["-t", f"{max(0.01, duration):.3f}"]
    cmd += ["-i", str(path), "-map", f"0:a:{track}", "-vn", "-ac", str(channels),
            "-ar", str(sample_rate), "-f", "f32le", "pipe:1"]
    proc = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL)
    if proc.returncode != 0:
        raise MediaError(f"Falha ao ler áudio: {proc.stderr.decode(errors='ignore')[-400:]}")
    data = np.frombuffer(proc.stdout, dtype=np.float32)
    if channels > 1:
        data = data[: (data.size // channels) * channels].reshape(-1, channels)
    return data


def analysis_size(info: dict, height: int = 108) -> tuple[int, int]:
    aspect = (info.get("width") or 16) / max(1, info.get("height") or 9)
    w = int(round(height * min(2.5, max(0.5, aspect)) / 2)) * 2
    return max(64, w), height


def iter_frames(path: str | Path, fps: float, width: int, height: int,
                hdr: bool = False) -> Iterator[np.ndarray]:
    """Quadros RGB pequenos (height, width, 3) amostrados a `fps`."""
    vf = f"fps={fps},scale={width}:{height}:flags=area"
    if hdr:
        vf = f"fps={fps}," + tonemap_filter() + f",scale={width}:{height}:flags=area"
    cmd = [ffmpeg_bin(), "-v", "error", *hwaccel_args(), "-i", str(path), "-map", "0:v:0",
           "-an", "-sn", "-vf", vf, "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
    frame_bytes = width * height * 3
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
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
        proc.kill()
        proc.wait()


# ---------------------------------------------------------------------------
# Proxy, miniaturas e onda
# ---------------------------------------------------------------------------

def needs_proxy(info: dict) -> bool:
    """Navegadores tocam bem H.264/VP9/AV1 8-bit em MP4/WebM. O resto ganha proxy."""
    ok_codecs = {"h264", "vp8", "vp9", "av1"}
    container = info.get("container", "")
    ok_container = any(c in container for c in ("mp4", "mov", "webm", "matroska"))
    ok_pix = info.get("pix_fmt") in (None, "", "yuv420p", "yuvj420p")
    ok_audio = info.get("acodec") in (None, "aac", "mp3", "opus", "vorbis")
    return info.get("hdr") or not (info.get("vcodec") in ok_codecs and ok_container and ok_pix and ok_audio)


def make_proxy(src: str | Path, dst: str | Path, info: dict, height: int = 540,
               progress: Callable[[float], None] | None = None) -> None:
    """Cópia leve para pré-visualização (keyframes frequentes = busca rápida)."""
    fps_str, fps = output_rate(info.get("fps", 30), 30)
    vf = f"fps={fps_str},scale=-2:'min({height},ih)':flags=bicubic"
    if info.get("hdr"):
        vf = tonemap_filter() + "," + vf
    cmd = [ffmpeg_bin(), "-y", "-v", "error", *hwaccel_args(), "-i", str(src), "-map", "0:v:0"]
    tracks = info.get("audio_tracks") or []
    if info.get("has_audio") and len(tracks) > 1:
        # Várias faixas (jogo + microfone): a prévia toca todas juntas; as
        # faixas extras viram mono nos dois lados (voz gravada só num canal).
        n = min(4, len(tracks))
        parts = ["[0:a:0]aresample=48000,aformat=channel_layouts=stereo[pa0]"]
        parts += [f"[0:a:{i}]aresample=48000,aformat=channel_layouts=mono,pan=stereo|c0=c0|c1=c0[pa{i}]"
                  for i in range(1, n)]
        parts.append("".join(f"[pa{i}]" for i in range(n))
                     + f"amix=inputs={n}:normalize=0:duration=first,alimiter=limit=0.95[paout]")
        cmd += ["-filter_complex", ";".join(parts), "-map", "[paout]"]
    elif info.get("has_audio"):
        cmd += ["-map", "0:a:0"]
    cmd += ["-vf", vf, "-c:v", "libx264", "-preset", "superfast", "-crf", "27",
            "-pix_fmt", "yuv420p", "-g", str(max(1, int(round(fps / 2)))),
            "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-movflags", "+faststart", str(dst)]
    run(cmd, "Proxy", float(info.get("duration") or 0), progress)


def filmstrip_interval(duration: float, max_thumbs: int = 300) -> float:
    return max(2.0, math.ceil(duration / max_thumbs))


def make_filmstrip(src: str | Path, dst: str | Path, info: dict, interval: float,
                   w: int = 160, h: int = 90, cols: int = 10) -> dict:
    """Uma imagem com miniaturas a cada `interval` s (para a timeline)."""
    n = max(1, int(math.ceil(info["duration"] / interval)))
    rows = int(math.ceil(n / cols))
    vf = f"fps=1/{interval},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},tile={cols}x{rows}"
    if info.get("hdr"):
        vf = tonemap_filter() + "," + vf
    cmd = [ffmpeg_bin(), "-y", "-v", "error", "-skip_frame", "nokey", *hwaccel_args(), "-i", str(src),
           "-map", "0:v:0", "-an", "-vf", vf, "-frames:v", "1", "-q:v", "5", str(dst)]
    run(cmd, "Miniaturas")
    return {"interval": interval, "w": w, "h": h, "cols": cols, "count": n}


def waveform_peaks(samples: np.ndarray, sample_rate: int, per_second: int = 50) -> bytes:
    """Picos (0..255) a `per_second` amostras/s para desenhar a onda."""
    if samples.size == 0:
        return b""
    block = max(1, sample_rate // per_second)
    m = samples.size // block
    if m == 0:
        return b""
    peaks = np.abs(samples[: m * block]).reshape(m, block).max(axis=1)
    peaks = np.sqrt(np.clip(peaks, 0, 1))  # escala perceptual
    return (peaks * 255).astype(np.uint8).tobytes()


# ---------------------------------------------------------------------------
# Encoder
# ---------------------------------------------------------------------------

HW_ENCODERS = ("h264_nvenc", "h264_qsv", "h264_videotoolbox")


@functools.lru_cache(maxsize=8)
def encoder_works(name: str) -> bool:
    cmd = [ffmpeg_bin(), "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=256x256:r=30:d=0.3",
           "-c:v", name, "-f", "null", "-"]
    try:
        return subprocess.run(cmd, capture_output=True, timeout=30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def pick_encoder(preference: str = "auto") -> str:
    pref = (preference or "auto").strip()
    if pref != "auto":
        return pref if encoder_works(pref) else "libx264"
    for enc in HW_ENCODERS:
        if encoder_works(enc):
            return enc
    return "libx264"


# ---------------------------------------------------------------------------
# Texto
# ---------------------------------------------------------------------------

def find_font() -> str | None:
    """Fonte para textos (gancho, legendas, thumbnails): a embutida (OFL) primeiro."""
    env = os.environ.get("THAUSEM_FONT")
    if env and Path(env).exists():
        return env
    if DISPLAY_FONT.exists():
        return str(DISPLAY_FONT)
    for c in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
              "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "C:/Windows/Fonts/arialbd.ttf"):
        if Path(c).exists():
            return c
    return None


def ffmpeg_path_escape(path: str) -> str:
    """Escapa um caminho para uso dentro de uma opção de filtro do FFmpeg."""
    p = str(path).replace("\\", "/")
    p = p.replace(":", "\\:")
    return p.replace("'", "\\'")
