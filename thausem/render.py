"""Renderização com FFmpeg, no padrão de entrega das plataformas.

Etapa 1 — segmentos. Cada trecho contínuo da origem (clipes vizinhos sem corte
entre eles) vira um arquivo, num único processo FFmpeg:
  taxa de quadros constante -> cor/HDR convertida para BT.709 -> enquadramento
  (16:9, ultrawide, 9:16 recortado, com fundo desfocado, ou câmera do streamer
  em cima) -> correção de cor + LUT + nitidez -> pedaços com velocidade
  (rampas), zoom com curva suave e câmera lenta suavizada -> textos (ASS).
  O áudio sai em duas trilhas separadas (jogo e voz). Cada pedaço tem o número
  exato de quadros e amostras calculado na linha do tempo inteira, então nada
  dessincroniza, por mais cortes que o vídeo tenha.

Etapa 2 — final. Junta os segmentos (vídeo copiado, sem perda) e mixa o áudio:
  jogo (passa-alta, compressor), voz (redução de ruído, de-esser, presença,
  compressor), música com ducking sob a voz e o jogo, efeitos sonoros, e
  loudness medido em passadas até o alvo (LUFS) com limitador de pico
  verdadeiro (sobreamostragem 4x).
"""

from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import media, overlay, sfx
from .analysis import region_rect
from .profiles import NEUTRAL_COLOR, PLATFORMS, YOUTUBE_BITRATE, get_profile
from .retime import Piece, clip_pieces, sequence, src_to_out_in_clip

SR = 48000
CEILING = 0.80          # teto do limitador (-1,9 dBFS com sobreamostragem): sobra para o AAC
TRUE_PEAK_MAX = -1.0    # pico verdadeiro máximo no arquivo final (recomendação das plataformas)
ProgressFn = Callable[[float, str], None]


class RenderError(RuntimeError):
    pass


class RenderCancelled(RenderError):
    pass


QUALITY = {
    "rapida": {"x264": "veryfast", "crf": 20, "nvenc": "p4", "qsv": "veryfast", "cap": 1.5},
    "alta": {"x264": "fast", "crf": 18, "nvenc": "p5", "qsv": "medium", "cap": 2.0},
    "maxima": {"x264": "slow", "crf": 16, "nvenc": "p7", "qsv": "slow", "cap": 3.0},
}

DEFAULT_EXPORT = {
    "resolution": "auto",     # auto | 720 | 1080 | 1440 | 2160
    "fps": "auto",            # auto (a da gravação, até 60) | 24 | 25 | 30 | 50 | 60
    "quality": "alta",        # rapida | alta | maxima
    "fit": "auto",            # auto | fill | fit | stretch
    "smoothing": "blend",     # câmera lenta: off | blend | optical
    "slowmo_audio": "pitch",  # pitch (grave, estilo frag movie) | tempo (mantém o tom)
    "end_screen": 0.0,        # segundos de tela final para os elementos do YouTube (5–20)
    "fade_out_video": 0.5,    # escurece no fim do vídeo principal
    "burn_captions": False,   # legenda gravada no vídeo principal (o padrão é o arquivo .srt)
    "encoder": "auto",
}


def export_settings(project: dict) -> dict:
    return {**DEFAULT_EXPORT, **(project.get("export") or {})}


# ---------------------------------------------------------------------------
# Quadros, tamanhos e encoder
# ---------------------------------------------------------------------------

def choose_rate(src_fps: float, pref) -> tuple[str, float]:
    if pref in (None, "", "auto", 0, "0"):
        return media.output_rate(src_fps, 60)
    try:
        target = float(pref)
    except (TypeError, ValueError):
        return media.output_rate(src_fps, 60)
    ntsc = any(abs(src_fps - r) < 0.05 for r in (23.976, 29.97, 59.94, 119.88))
    if ntsc and target in (24, 30, 60):
        n = int(target) * 1000
        return f"{n}/1001", n / 1001
    return (f"{int(target)}" if target == int(target) else f"{target:g}"), target


def _even(x: float) -> int:
    return max(2, int(round(x / 2)) * 2)


def main_canvas(info: dict, export: dict) -> tuple[int, int, str]:
    """Tamanho do vídeo principal e o modo de enquadramento."""
    sw, sh = info["width"], info["height"]
    res = export.get("resolution", "auto")
    if res in (None, "", "auto"):
        H = 1440 if sh >= 1440 else (1080 if sh >= 900 else 720)
    else:
        H = int(res)
    H = max(360, min(2160, H))
    aspect = sw / max(1, sh)
    W = _even(H * 16 / 9)
    fit = export.get("fit", "auto")
    if fit == "auto":
        if abs(aspect - 16 / 9) < 0.03:
            return W, H, "scale"
        if aspect > 16 / 9:
            # Ultrawide: mantém a proporção (o YouTube se adapta), até 2,4:1.
            return _even(H * min(aspect, 2.4)), H, ("scale" if aspect <= 2.4 else "fill")
        return W, H, "fitblur"
    return W, H, fit if fit in ("fill", "fit", "stretch") else "scale"


def bitrate_class(W: int, H: int, fps: float) -> float:
    short_side = min(W, H)
    cls = min((720, 1080, 1440, 2160), key=lambda c: abs(c - short_side))
    return YOUTUBE_BITRATE[(cls, fps > 31)]


def video_args(encoder: str, quality: str, W: int, H: int, fps: float) -> list[str]:
    q = QUALITY.get(quality, QUALITY["alta"])
    rec = bitrate_class(W, H, fps)
    cap = rec * q["cap"]
    gop = str(max(1, int(round(fps / 2))))   # YouTube: GOP fechado de meia taxa de quadros
    tags = ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv"]
    if encoder == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", q["nvenc"], "-tune", "hq", "-rc", "vbr",
                "-cq", str(q["crf"] + 1), "-b:v", f"{rec:g}M", "-maxrate", f"{cap:g}M",
                "-bufsize", f"{cap * 2:g}M", "-profile:v", "high", "-bf", "2", "-g", gop,
                "-spatial-aq", "1", "-pix_fmt", "yuv420p"] + tags
    if encoder == "h264_qsv":
        return ["-c:v", "h264_qsv", "-preset", q["qsv"], "-global_quality", str(q["crf"] + 2),
                "-maxrate", f"{cap:g}M", "-bufsize", f"{cap * 2:g}M", "-profile:v", "high",
                "-bf", "2", "-g", gop, "-pix_fmt", "nv12"] + tags
    if encoder == "h264_videotoolbox":
        return ["-c:v", "h264_videotoolbox", "-b:v", f"{rec * 1.5:g}M", "-maxrate", f"{cap:g}M",
                "-bufsize", f"{cap * 2:g}M", "-profile:v", "high", "-g", gop,
                "-pix_fmt", "yuv420p"] + tags
    return ["-c:v", "libx264", "-preset", q["x264"], "-crf", str(q["crf"]), "-maxrate", f"{cap:g}M",
            "-bufsize", f"{cap * 2:g}M", "-profile:v", "high", "-bf", "2", "-g", gop,
            "-pix_fmt", "yuv420p"] + tags


# ---------------------------------------------------------------------------
# Filtros de imagem
# ---------------------------------------------------------------------------

class Graph:
    """Monta um filtergraph com rótulos únicos."""

    def __init__(self) -> None:
        self.parts: list[str] = []
        self.n = 0

    def label(self, prefix: str = "x") -> str:
        self.n += 1
        return f"{prefix}{self.n}"

    def chain(self, inputs: list[str] | str, filters: list[str] | str, prefix: str = "x",
              outputs: int = 1) -> list[str]:
        ins = [inputs] if isinstance(inputs, str) else inputs
        flt = filters if isinstance(filters, str) else ",".join(f for f in filters if f)
        outs = [self.label(prefix) for _ in range(outputs)]
        self.parts.append("".join(f"[{i}]" for i in ins) + (flt or "null") + "".join(f"[{o}]" for o in outs))
        return outs

    def one(self, inputs: list[str] | str, filters: list[str] | str, prefix: str = "x") -> str:
        return self.chain(inputs, filters, prefix)[0]

    def text(self) -> str:
        return ";\n".join(self.parts)


def input_color_filters(info: dict) -> list[str]:
    """Converte a origem para BT.709 limitado (HDR -> SDR com tonemap)."""
    if info.get("hdr"):
        return [media.tonemap_filter()]
    m = media.input_matrix(info)
    full = media.input_range(info) == "full"
    if m == "bt709" and not full:
        return []
    tagged = bool(info.get("color_space")) and info.get("color_space") != "unknown"
    opts = ["all=bt709", "range=tv", "fast=1", "format=yuv420p"]
    if not tagged:
        opts.append("iall=" + ("bt601-6-525" if m == "bt601" else m))
    return ["colorspace=" + ":".join(opts)]


def blur_bg(g: Graph, inp: str, W: int, H: int) -> str:
    """Fundo desfocado (calculado em 1/4 da resolução: rápido e suave)."""
    w4, h4 = _even(W / 4), _even(H / 4)
    return g.one(inp, [f"scale={w4}:{h4}:force_original_aspect_ratio=increase", f"crop={w4}:{h4}",
                       "gblur=sigma=10", "eq=brightness=-0.10:saturation=1.15",
                       f"scale={W}:{H}:flags=bicubic"], "bg")


def layout_main(g: Graph, inp: str, W: int, H: int, mode: str) -> str:
    if mode in ("scale", "stretch"):
        return g.one(inp, [f"scale={W}:{H}:flags=lanczos", "setsar=1"], "lay")
    if mode == "fill":
        return g.one(inp, [f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos",
                           f"crop={W}:{H}", "setsar=1"], "lay")
    if mode == "fit":
        return g.one(inp, [f"scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos",
                           f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black", "setsar=1"], "lay")
    a, b = g.chain(inp, "split=2", "sp", 2)
    bg = blur_bg(g, a, W, H)
    fg = g.one(b, f"scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos", "fg")
    return g.one([bg, fg], ["overlay=(W-w)/2:(H-h)/2", "setsar=1"], "lay")


def _crop_box(sw: int, sh: int, aspect: float, cx: float, cz: float) -> tuple[int, int, int, int]:
    """Janela de proporção `aspect` (w/h) na origem, centrada em cx, com zoom cz."""
    cw = min(sw, sh * aspect) / cz
    ch = cw / aspect
    cw, ch = min(_even(cw), sw - sw % 2), min(_even(ch), sh - sh % 2)
    x = int((sw - cw) * cx)
    y = int((sh - ch) / 2)
    return cw, ch, x, y


def vertical_geometry(short: dict, sw: int, sh: int, W: int, H: int) -> dict:
    layout = short.get("layout", "crop")
    cx = min(1.0, max(0.0, float(short.get("crop_x", 0.5))))
    cz = min(3.0, max(1.0, float(short.get("crop_zoom", 1.0))))
    fc = short.get("facecam")
    if layout == "split" and not (fc and fc.get("w", 0) > 0.02 and fc.get("h", 0) > 0.02):
        layout = "crop"
    geo = {"layout": layout, "cx": cx, "cz": cz}
    if layout == "blur":
        fgw = _even(W * cz)
        fgh = _even(fgw * sh / sw)
        geo.update(fg_w=fgw, fg_h=min(fgh, H), fg_y=(H - min(fgh, H)) // 2)
    elif layout == "split":
        ratio = min(0.5, max(0.25, float(short.get("split_ratio", 0.38))))
        top_h = _even(H * ratio)
        geo.update(top_h=top_h, bottom_h=H - top_h)
    return geo


def layout_vertical(g: Graph, inp: str, W: int, H: int, short: dict, sw: int, sh: int,
                    geo: dict) -> str:
    layout, cx, cz = geo["layout"], geo["cx"], geo["cz"]
    if layout == "blur":
        a, b = g.chain(inp, "split=2", "sp", 2)
        bg = blur_bg(g, a, W, H)
        fg = g.one(b, [f"scale={geo['fg_w']}:-2:flags=lanczos",
                       f"crop='min(iw,{W})':'min(ih,{H})':'(iw-ow)*{cx:.4f}':'(ih-oh)/2'"], "fg")
        return g.one([bg, fg], ["overlay=(W-w)/2:(H-h)/2", "setsar=1"], "lay")
    if layout == "split":
        fc = short["facecam"]
        fx, fy = int(fc["x"] * sw), int(fc["y"] * sh)
        fw, fh = _even(min(sw - fx, fc["w"] * sw)), _even(min(sh - fy, fc["h"] * sh))
        top_h, bot_h = geo["top_h"], geo["bottom_h"]
        a, b = g.chain(inp, "split=2", "sp", 2)
        top = g.one(a, [f"crop={fw}:{fh}:{fx}:{fy}",
                        f"scale={W}:{top_h}:force_original_aspect_ratio=increase:flags=lanczos",
                        f"crop={W}:{top_h}"], "top")
        cw, ch, x, y = _crop_box(sw, sh, W / bot_h, cx, cz)
        bot = g.one(b, [f"crop={cw}:{ch}:{x}:{y}", f"scale={W}:{bot_h}:flags=lanczos"], "bot")
        return g.one([top, bot], ["vstack", "setsar=1"], "lay")
    cw, ch, x, y = _crop_box(sw, sh, W / H, cx, cz)
    return g.one(inp, [f"crop={cw}:{ch}:{x}:{y}", f"scale={W}:{H}:flags=lanczos", "setsar=1"], "lay")


def hud_box(project: dict, short: dict, sw: int, sh: int, W: int, H: int, geo: dict) -> dict | None:
    """Recorte do HUD (kill feed) mostrado no vertical, que o recorte central cortaria."""
    if not short.get("hud"):
        return None
    try:
        profile = get_profile(project.get("mode", "free"))
    except KeyError:
        return None
    region = next((r for r in profile.regions if r.role == "killfeed"), None)
    if region is None:
        return None
    x, y, w, h = region_rect(region, sw, sh)
    plat = PLATFORMS.get(short.get("platform", "tiktok"), PLATFORMS["tiktok"])
    bw = _even(W * 0.56)
    bh = _even(bw * h / max(1, w))
    margin = _even(W * 0.03)
    bx = W - bw - margin
    if geo["layout"] == "split":
        by = geo["top_h"] + margin
    elif geo["layout"] == "blur" and geo["fg_y"] - bh - margin >= H * plat.get("safe_top", 0.1):
        by = geo["fg_y"] - bh - margin
    else:
        by = _even(H * 0.27)
    return {"crop": (_even(w), _even(h), x, y), "size": (bw, bh), "pos": (bx, by)}


def color_graph(g: Graph, inp: str, color: dict, lut_file: str | None, lut_mix: float) -> str:
    c = {**NEUTRAL_COLOR, **(color or {})}
    filters: list[str] = []
    b0 = min(0.3, max(0.0, float(c["black"])))
    w0 = min(1.0, max(0.6, float(c["white"])))
    if w0 - b0 < 0.3:
        w0 = b0 + 0.3
    con = min(2.5, max(0.3, float(c["contrast"])))
    br = min(0.5, max(-0.5, float(c["brightness"])))
    gam = min(3.0, max(0.3, float(c["gamma"])))
    sat = min(3.0, max(0.0, float(c["saturation"])))
    luma = not (b0 == 0 and w0 == 1 and abs(con - 1) < 1e-3 and abs(br) < 1e-3 and abs(gam - 1) < 1e-3)
    lut_parts = []
    if luma:
        # Níveis (preto/branco) + contraste + brilho + gama numa única LUT,
        # calculada na faixa de vídeo (16–235), sem estourar.
        k = 1 / (w0 - b0)
        A = k * con
        B = -b0 * k * con - 0.5 * con + 0.5 + br
        v = f"clip({A:.5f}*(val-16)/219+({B:.5f}),0,1)"
        if abs(gam - 1) > 1e-3:
            v = f"pow({v},{1 / gam:.5f})"
        lut_parts.append(f"y='16+219*{v}'")
    if abs(sat - 1) > 1e-3:
        lut_parts.append(f"u='clip(128+(val-128)*{sat:.4f},16,240)'")
        lut_parts.append(f"v='clip(128+(val-128)*{sat:.4f},16,240)'")
    if lut_parts:
        filters.append("lutyuv=" + ":".join(lut_parts))
    vib = min(2.0, max(-2.0, float(c["vibrance"])))
    if abs(vib) > 1e-3:
        filters.append(f"vibrance=intensity={vib:.3f}")
    temp = min(1.0, max(-1.0, float(c["temperature"])))
    if abs(temp) > 1e-3:
        filters.append(f"colortemperature=temperature={6500 * 2 ** (-temp * 0.6):.0f}:pl=1")
    tint = min(1.0, max(-1.0, float(c["tint"])))
    if abs(tint) > 1e-3:
        filters.append(f"colorbalance=gs={-tint * 0.06:.3f}:gm={-tint * 0.12:.3f}:gh={-tint * 0.06:.3f}:pl=1")
    out = g.one(inp, filters, "col") if filters else inp
    if lut_file:
        mix = min(1.0, max(0.0, float(lut_mix)))
        if mix >= 0.99:
            out = g.one(out, f"lut3d=file={lut_file}:interp=tetrahedral", "lut")
        elif mix > 0.01:
            a, b = g.chain(out, "split=2", "sp", 2)
            l = g.one(a, f"lut3d=file={lut_file}:interp=tetrahedral", "lut")
            out = g.one([l, b], f"blend=all_mode=normal:all_opacity={mix:.3f}", "lutmix")
    sh = min(1.5, max(0.0, float(c["sharpen"])))
    if sh > 1e-3:
        # Nitidez só na luminância, na resolução final (compensa a compressão das plataformas).
        out = g.one(out, f"unsharp=lx=5:ly=5:la={sh * 0.8:.3f}:cx=5:cy=5:ca=0", "sh")
    return out


def zoom_expr(clip: dict, offset: float) -> str:
    """Zoom com curva suave: entra em `zoom_ease` s, segura, e sai no fim do clipe."""
    Z = max(1.0, float(clip.get("zoom", 1.0)))
    L = max(0.05, float(clip["end"]) - float(clip["start"]))
    E = max(0.02, min(L / 2, float(clip.get("zoom_ease", 0.12) or 0.12)))
    u = f"(it+{offset:.4f})"
    return (f"st(0,clip({u}/{E:.4f},0,1));st(1,clip(({L:.4f}-{u})/{E:.4f},0,1));"
            f"1+{Z - 1:.4f}*ld(0)*ld(0)*(3-2*ld(0))*ld(1)*ld(1)*(3-2*ld(1))")


def zoom_at(clip: dict, src_t: float) -> float:
    Z = max(1.0, float(clip.get("zoom", 1.0)))
    if Z <= 1.0:
        return 1.0
    L = max(0.05, float(clip["end"]) - float(clip["start"]))
    E = max(0.02, min(L / 2, float(clip.get("zoom_ease", 0.12) or 0.12)))
    u = src_t - float(clip["start"])
    a = min(1.0, max(0.0, u / E))
    b = min(1.0, max(0.0, (L - u) / E))
    sm = lambda x: x * x * (3 - 2 * x)  # noqa: E731
    return 1 + (Z - 1) * sm(a) * sm(b)


# ---------------------------------------------------------------------------
# Plano de segmentos
# ---------------------------------------------------------------------------

@dataclass
class Seg:
    items: list[tuple[dict, list[Piece]]] = field(default_factory=list)   # (clipe, pedaços)
    src_start: float = 0.0
    src_end: float = 0.0
    out_start: float = 0.0
    out_len: float = 0.0
    still: bool = False          # tela final (quadro congelado)

    @property
    def pieces(self) -> list[Piece]:
        return [p for _c, ps in self.items for p in ps]


def sanitize_clips(clips: list[dict], duration: float) -> list[dict]:
    out = []
    for c in clips:
        if not c.get("enabled", True):
            continue
        s = max(0.0, min(duration, float(c.get("start", 0))))
        e = max(0.0, min(duration, float(c.get("end", 0))))
        if e - s < 0.04:
            continue
        out.append({**c, "start": s, "end": e,
                    "speed": min(8.0, max(0.1, float(c.get("speed", 1.0) or 1.0))),
                    "ramp": min(5.0, max(0.0, float(c.get("ramp", 0.0) or 0.0))),
                    "zoom": min(3.0, max(1.0, float(c.get("zoom", 1.0) or 1.0))),
                    "zoom_ease": min(5.0, max(0.0, float(c.get("zoom_ease", 0.0) or 0.0)))})
    return out


def _plain(c: dict) -> bool:
    return abs(float(c.get("speed", 1.0)) - 1.0) < 1e-6 and float(c.get("zoom", 1.0)) <= 1.0


def plan_segments(clips: list[dict], max_items: int = 24) -> list[Seg]:
    """Agrupa clipes vizinhos na origem (sem corte entre eles) num segmento."""
    segs: list[Seg] = []
    for c, o0, o1 in sequence(clips):
        ps = clip_pieces(c)
        if not ps:
            continue
        if segs and not segs[-1].still and abs(segs[-1].src_end - c["start"]) < 1e-3 \
                and len(segs[-1].items) < max_items:
            seg = segs[-1]
        else:
            seg = Seg(src_start=c["start"], out_start=o0)
            segs.append(seg)
        last = seg.items[-1] if seg.items else None
        if last and _plain(last[0]) and _plain(c):
            merged = {**last[0], "end": c["end"]}
            seg.items[-1] = (merged, [Piece(merged["start"], merged["end"], 1.0)])
        else:
            seg.items.append((c, ps))
        seg.src_end = c["end"]
        seg.out_len = o1 - seg.out_start
    return segs


def warp_expr(clip: dict, pieces: list[Piece]) -> str:
    """setpts com a integral da velocidade (rampa contínua, um ramo por clipe)."""
    speeds = {round(p.speed, 6) for p in pieces}
    if len(speeds) == 1:
        return f"setpts=PTS/{pieces[0].speed:.5f}"
    terms = []
    for p in pieces:
        a = p.start - clip["start"]
        L = p.end - p.start
        terms.append(f"clip(T-{a:.5f},0,{L:.5f})/{p.speed:.5f}")
    return "setpts='(" + "+".join(terms) + ")/TB'"


# ---------------------------------------------------------------------------
# Execução do FFmpeg (progresso e cancelamento)
# ---------------------------------------------------------------------------

def run_ffmpeg(cmd: list[str], total: float | None = None, progress: Callable[[float], None] | None = None,
               cancel: threading.Event | None = None, cwd: str | Path | None = None) -> str:
    cmd = cmd[:1] + ["-hide_banner", "-nostdin", "-progress", "pipe:1", "-nostats"] + cmd[1:]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="ignore", cwd=cwd)
    err_lines: list[str] = []

    def read_err() -> None:
        assert proc.stderr is not None
        for line in proc.stderr:
            err_lines.append(line)
            if len(err_lines) > 400:
                del err_lines[:200]

    t = threading.Thread(target=read_err, daemon=True)
    t.start()
    assert proc.stdout is not None
    for line in proc.stdout:
        if cancel is not None and cancel.is_set():
            proc.kill()
            proc.wait()
            raise RenderCancelled("Cancelado.")
        if progress and total and line.startswith("out_time_us="):
            try:
                us = int(line.split("=", 1)[1])
                progress(min(1.0, max(0.0, us / 1e6 / total)))
            except ValueError:
                pass
    code = proc.wait()
    t.join(timeout=5)
    err = "".join(err_lines)
    if cancel is not None and cancel.is_set():
        raise RenderCancelled("Cancelado.")
    if code != 0:
        raise RenderError(err[-2500:])
    return err


# ---------------------------------------------------------------------------
# Segmento
# ---------------------------------------------------------------------------

@dataclass
class Job:
    project: dict
    info: dict
    source: Path
    workdir: Path
    W: int
    H: int
    fit: str
    rate: tuple[str, float]
    export: dict
    encoder: str
    short: dict | None
    tracks: dict[str, list[dict]]
    lut_file: str | None
    lut_mix: float
    ass_file: str | None
    hud: dict | None
    geo: dict | None
    total_out: float
    fade_out_video: float


def _frame(t: float, fps: float) -> int:
    return int(round(t * fps + 1e-6))


def _sample(t: float) -> int:
    return int(round(t * SR + 1e-6))


def _atempo(speed: float) -> list[str]:
    out, s = [], speed
    while s > 2.0:
        out.append("atempo=2.0")
        s /= 2.0
    while s < 0.5:
        out.append("atempo=0.5")
        s /= 0.5
    if abs(s - 1.0) > 1e-4:
        out.append(f"atempo={s:.5f}")
    return out


def _video_base(g: Graph, job: Job, pre_rate: str) -> str:
    """Do quadro da origem até a imagem final (sem os efeitos por pedaço)."""
    v = g.one("0:v", [f"fps={pre_rate}", *input_color_filters(job.info)], "in")
    if job.hud:
        v, hsrc = g.chain(v, "split=2", "sp", 2)
    sw, sh = job.info["width"], job.info["height"]
    if job.short is None:
        lay = layout_main(g, v, job.W, job.H, job.fit)
    else:
        lay = layout_vertical(g, v, job.W, job.H, job.short, sw, sh, job.geo or {})
    out = color_graph(g, lay, job.project.get("color", {}), job.lut_file, job.lut_mix)
    if job.hud:
        cw, ch, x, y = job.hud["crop"]
        bw, bh = job.hud["size"]
        bx, by = job.hud["pos"]
        hud = g.one(hsrc, [f"crop={cw}:{ch}:{x}:{y}", f"scale={bw}:{bh}:flags=lanczos",
                           "pad=iw+8:ih+8:4:4:color=black@0.55"], "hud")
        out = g.one([out, hud], f"overlay={bx - 4}:{by - 4}", "ovl")
    return out


def segment_graph(job: Job, seg: Seg) -> tuple[str, str, list[str], int, int]:
    """Filtergraph de um segmento: (texto, rótulo do vídeo, rótulos de áudio, quadros, amostras)."""
    g = Graph()
    out_rate_s, out_rate = job.rate
    src_rate_s, src_rate = media.output_rate(job.info.get("fps") or 30, 240)
    min_speed = min(p.speed for p in seg.pieces)
    pre_s, pre = (src_rate_s, src_rate) if (src_rate > out_rate + 0.5 and min_speed < 0.999) \
        else (out_rate_s, out_rate)
    base = _video_base(g, job, pre_s)

    # Fronteiras exatas na linha do tempo inteira: quadros por clipe, amostras por pedaço.
    t = seg.out_start
    item_bounds = [t]
    for _c, ps in seg.items:
        t += sum(p.out_len for p in ps)
        item_bounds.append(t)
    frames = [_frame(b, out_rate) for b in item_bounds]

    n = len(seg.items)
    vins = g.chain(base, f"split={n}", "vs", n) if n > 1 else [base]
    smoothing = job.export.get("smoothing", "blend")
    vouts = []
    for k, ((c, ps), vi) in enumerate(zip(seg.items, vins)):
        a, b = c["start"] - seg.src_start, c["end"] - seg.src_start
        f = [f"trim=start={a:.5f}:end={b:.5f}", "setpts=PTS-STARTPTS"]
        if c.get("zoom", 1.0) > 1.0:
            f.append(f"zoompan=z='{zoom_expr(c, 0.0)}':x='iw/2-(iw/zoom/2)'"
                     f":y='ih/2-(ih/zoom/2)':d=1:s={job.W}x{job.H}:fps={pre_s}")
        slow = min(p.speed for p in ps)
        if any(abs(p.speed - 1.0) > 1e-4 for p in ps):
            f.append(warp_expr(c, ps))
            if slow < 1.0 and pre * slow < out_rate - 0.5:
                if smoothing == "blend":
                    f.append(f"minterpolate=fps={out_rate_s}:mi_mode=blend")
                elif smoothing == "optical":
                    f += [f"scale={_even(job.W / 2)}:{_even(job.H / 2)}",
                          f"minterpolate=fps={out_rate_s}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1",
                          f"scale={job.W}:{job.H}:flags=bicubic"]
        nf = max(1, frames[k + 1] - frames[k])
        f += [f"fps={out_rate_s}", "tpad=stop_mode=clone:stop=6", f"trim=end_frame={nf}",
              "setpts=PTS-STARTPTS"]
        vouts.append(g.one(vi, f, "vp"))
    v = g.one(vouts, f"concat=n={n}:v=1:a=0", "vc") if n > 1 else vouts[0]
    total_frames = frames[-1] - frames[0]
    t0 = frames[0] / out_rate
    post = []
    if job.ass_file:
        post += [f"setpts=PTS+{t0:.6f}/TB", f"ass=filename={job.ass_file}:fontsdir=fonts",
                 "setpts=PTS-STARTPTS"]
    if job.fade_out_video > 0 and frames[-1] >= _frame(job.total_out, out_rate):
        d = min(job.fade_out_video, total_frames / out_rate)
        post.append(f"fade=t=out:st={total_frames / out_rate - d:.4f}:d={d:.4f}")
    post.append("format=yuv420p")
    vlabel = g.one(v, post, "vout")

    # Áudio: pedaços de mesma velocidade unidos; cada um com o número exato de amostras.
    apieces: list[Piece] = []
    for p in seg.pieces:
        if apieces and abs(apieces[-1].end - p.start) < 1e-6 and abs(apieces[-1].speed - p.speed) < 1e-6:
            apieces[-1] = Piece(apieces[-1].start, p.end, p.speed)
        else:
            apieces.append(p)
    bounds = [seg.out_start]
    for p in apieces:
        bounds.append(bounds[-1] + p.out_len)
    samples = [_sample(x) for x in bounds]
    # O total de amostras segue a contagem de quadros (vídeo e áudio terminam juntos).
    samples[-1] = _sample(frames[-1] / out_rate)
    samples[0] = _sample(frames[0] / out_rate)
    total_samples = samples[-1] - samples[0]
    m = len(apieces)
    alabels = []
    pitch = job.export.get("slowmo_audio", "pitch") == "pitch"
    for stem in ("game", "voice"):
        tracks = job.tracks.get(stem) or []
        if not tracks:
            alabels.append(g.one("1:a", [f"atrim=end_sample={total_samples}"], f"{stem}_null"))
            continue
        ins = []
        for tr in tracks:
            f = [f"aresample={SR}", "aformat=sample_fmts=fltp:channel_layouts=stereo"]
            if tr.get("mono_fix") == "left":
                f.append("pan=stereo|c0=c0|c1=c0")
            elif tr.get("mono_fix") == "right":
                f.append("pan=stereo|c0=c1|c1=c1")
            vol = float(tr.get("volume", 1.0))
            if abs(vol - 1.0) > 1e-3:
                f.append(f"volume={vol:.3f}")
            ins.append(g.one(f"0:a:{tr['index']}", f, f"{stem}_t"))
        src = ins[0] if len(ins) == 1 else g.one(ins, f"amix=inputs={len(ins)}:normalize=0", f"{stem}_mix")
        a_ins = g.chain(src, f"asplit={m}", f"{stem}_s", m) if m > 1 else [src]
        a_outs = []
        for k, (p, ai) in enumerate(zip(apieces, a_ins)):
            a, b = p.start - seg.src_start, p.end - seg.src_start
            f = [f"atrim=start={a:.5f}:end={b:.5f}", "asetpts=PTS-STARTPTS"]
            if abs(p.speed - 1.0) > 1e-4:
                if p.speed < 1.0 and pitch:
                    f += [f"asetrate={SR * p.speed:.3f}", f"aresample={SR}"]
                else:
                    f += _atempo(p.speed)
            ns = max(1, samples[k + 1] - samples[k])
            f += ["apad", f"atrim=end_sample={ns}", "asetpts=PTS-STARTPTS"]
            a_outs.append(g.one(ai, f, f"{stem}_p"))
        a = g.one(a_outs, f"concat=n={m}:v=0:a=1", f"{stem}_c") if m > 1 else a_outs[0]
        d = 0.008
        T = total_samples / SR
        a = g.one(a, [f"afade=t=in:d={d}", f"afade=t=out:st={max(0.0, T - d):.5f}:d={d}"], f"{stem}_out")
        alabels.append(a)
    return g.text(), vlabel, alabels, total_frames, total_samples


def still_graph(job: Job, seg: Seg) -> tuple[str, str, list[str], int, int]:
    """Tela final: último quadro desfocado e escurecido, parado."""
    g = Graph()
    out_rate_s, out_rate = job.rate
    f0, f1 = _frame(seg.out_start, out_rate), _frame(seg.out_start + seg.out_len, out_rate)
    s0, s1 = _sample(seg.out_start), _sample(seg.out_start + seg.out_len)
    nf, ns = max(1, f1 - f0), max(1, s1 - s0)
    base = _video_base(g, job, out_rate_s)
    v = g.one(base, ["trim=end_frame=1", "gblur=sigma=14", "eq=brightness=-0.12:saturation=0.9",
                     f"loop=loop={nf}:size=1:start=0", f"setpts=N/({out_rate_s})/TB",
                     f"trim=end_frame={nf}", "format=yuv420p"], "vout")
    a = g.chain("1:a", [f"atrim=end_sample={ns}", "asplit=2"], "null", 2)
    return g.text(), v, a, nf, ns


def render_segment(job: Job, seg: Seg, index: int, progress: Callable[[float], None] | None,
                   cancel: threading.Event | None) -> Path:
    if seg.still:
        graph, vl, als, nf, ns = still_graph(job, seg)
        ss, tt = max(0.0, seg.src_start - 0.05), 1.0
    else:
        graph, vl, als, nf, ns = segment_graph(job, seg)
        ss = seg.src_start
        tt = seg.src_end - seg.src_start + 0.6
    name = f"seg_{index:04d}.mkv"
    gfile = job.workdir / f"seg_{index:04d}.txt"
    gfile.write_text(graph, encoding="utf-8")
    cmd = [media.ffmpeg_bin(), "-y", "-ss", f"{ss:.5f}", "-t", f"{tt:.5f}", "-i", str(job.source),
           "-f", "lavfi", "-i", f"anullsrc=r={SR}:cl=stereo",
           "-filter_complex_script", gfile.name, "-map", f"[{vl}]"]
    for a in als:
        cmd += ["-map", f"[{a}]"]
    cmd += video_args(job.encoder, job.export.get("quality", "alta"), job.W, job.H, job.rate[1])
    cmd += ["-r", job.rate[0], "-frames:v", str(nf), "-c:a", "pcm_f32le", "-ar", str(SR), "-ac", "2",
            name]
    run_ffmpeg(cmd, nf / job.rate[1], progress, cancel, cwd=job.workdir)
    return job.workdir / name


# ---------------------------------------------------------------------------
# Mixagem final
# ---------------------------------------------------------------------------

def _game_chain(au: dict) -> list[str]:
    f = []
    hp = float(au.get("highpass", 30) or 0)
    if hp > 0:
        f.append(f"highpass=f={hp:.0f}:p=2")
    comp = float(au.get("compressor", 1.0) or 0)
    if comp > 0:
        # Segura estouros (tiros, explosões) e deixa o resto mais presente.
        f.append(f"acompressor=threshold=0.18:ratio={1.6 + 1.6 * comp:.2f}:attack=4:release=90:"
                 f"knee=3:makeup=1")
    gv = float(au.get("game_volume", 1.0))
    if abs(gv - 1) > 1e-3:
        f.append(f"volume={gv:.3f}")
    return f


def _voice_chain(au: dict) -> list[str]:
    ve = min(2.0, max(0.0, float(au.get("voice_enhance", 1.0) or 0)))
    f = ["highpass=f=80:p=2"]
    if ve > 0:
        f += [f"afftdn=nr={6 + 6 * ve:.1f}:nf=-45:tn=1",
              f"equalizer=f=250:t=q:w=1.0:g={-2.0 * ve:.2f}",       # tira o "embolado"
              f"equalizer=f=3200:t=q:w=1.2:g={2.5 * ve:.2f}",       # presença/inteligibilidade
              f"deesser=i={min(1.0, 0.35 * ve):.2f}:m=0.5:f=0.5:s=o",
              "acompressor=threshold=0.09:ratio=3:attack=6:release=120:knee=4:makeup=2"]
    vv = float(au.get("voice_volume", 1.0))
    if abs(vv - 1) > 1e-3:
        f.append(f"volume={vv:.3f}")
    return f


def mix_graph(au: dict, T: float, has_voice: bool, music_input: int | None, sfx_inputs: dict[str, int],
              sfx_events: list[tuple[str, float]]) -> tuple[str, str]:
    """Mixagem antes do ganho final: jogo, voz, música com ducking e efeitos."""
    g = Graph()
    duck = min(2.0, max(0.0, float(au.get("ducking", 1.0) or 0)))
    music = music_input is not None and float(au.get("music_volume", 0) or 0) > 0
    game = g.one("0:a:0", _game_chain(au), "g")
    voice = g.one("0:a:1", _voice_chain(au), "v") if has_voice else None
    mix_in = []
    v_sc: list[str] = []
    if voice is not None:
        need = 1 + (1 if duck > 0 else 0) + (1 if music and duck > 0 else 0)
        vs = g.chain(voice, f"asplit={need}", "vs", need) if need > 1 else [voice]
        mix_in.append(vs[0])
        v_sc = vs[1:]
    g_sc = None
    if music and duck > 0:
        game, g_sc = g.chain(game, "asplit=2", "gs", 2)
    if voice is not None and duck > 0:
        # Jogo abaixa um pouco quando você fala.
        game = g.one([game, v_sc.pop(0)], f"sidechaincompress=threshold=0.05:ratio={1.5 + duck:.2f}:"
                                         f"attack=20:release=350:makeup=1", "gd")
    mix_in.insert(0, game)
    if music:
        mv = float(au.get("music_volume", 0.22))
        m = g.one(f"{music_input}:a", [f"aresample={SR}", "aformat=sample_fmts=fltp:channel_layouts=stereo",
                                       f"atrim=duration={T:.4f}", "asetpts=PTS-STARTPTS", f"volume={mv:.3f}"], "m")
        if duck > 0:
            if v_sc:
                m = g.one([m, v_sc.pop(0)], f"sidechaincompress=threshold=0.02:ratio={4 + 6 * duck:.1f}:"
                                            f"attack=8:release=450", "mv")
            if g_sc:
                m = g.one([m, g_sc], f"sidechaincompress=threshold=0.08:ratio={1.5 + 2 * duck:.1f}:"
                                     f"attack=15:release=300", "mg")
        m = g.one(m, [f"afade=t=in:d={min(0.4, T / 4):.3f}",
                      f"afade=t=out:st={max(0.0, T - min(2.0, T / 4)):.3f}:d={min(2.0, T / 4):.3f}"], "mf")
        mix_in.append(m)
    sv = float(au.get("sfx", 0) or 0)
    if sfx_events and sv > 0:
        by_name: dict[str, list[float]] = {}
        for nm, t in sfx_events:
            by_name.setdefault(nm, []).append(t)
        fx_labels = []
        for nm, times in by_name.items():
            src = f"{sfx_inputs[nm]}:a"
            outs = g.chain(src, f"asplit={len(times)}", "fs", len(times)) if len(times) > 1 else [src]
            for o, t in zip(outs, times):
                ms = int(round(t * 1000))
                fx_labels.append(g.one(o, [f"aresample={SR}", f"adelay={ms}|{ms}"], "fd"))
        fx = g.one(fx_labels, [f"amix=inputs={len(fx_labels)}:normalize=0", f"volume={sv:.3f}"], "fx") \
            if len(fx_labels) > 1 else g.one(fx_labels[0], f"volume={sv:.3f}", "fx")
        mix_in.append(fx)
    mixed = g.one(mix_in, f"amix=inputs={len(mix_in)}:duration=first:normalize=0:dropout_transition=0", "mix") \
        if len(mix_in) > 1 else mix_in[0]
    out = g.one(mixed, [f"atrim=duration={T:.4f}"], "aout")
    return g.text(), out


def _parse_ebur(stderr: str) -> tuple[float | None, float | None]:
    i = re.findall(r"I:\s+(-?[\d.]+) LUFS", stderr)
    p = re.findall(r"Peak:\s+(-?[\d.]+|-inf) dBFS", stderr)
    li = float(i[-1]) if i else None
    if li is not None and li <= -69:
        li = None
    tp = None
    if p and p[-1] != "-inf":
        tp = float(p[-1])
    return li, tp


def measure_file(path: str | Path) -> tuple[float | None, float | None]:
    """(LUFS integrado, pico verdadeiro dBTP) de um arquivo."""
    proc = subprocess.run([media.ffmpeg_bin(), "-hide_banner", "-nostdin", "-i", str(path), "-map", "0:a:0",
                           "-af", "ebur128=peak=true:framelog=quiet", "-f", "null", "-"],
                          capture_output=True, text=True, encoding="utf-8", errors="ignore")
    return _parse_ebur(proc.stderr)


# ---------------------------------------------------------------------------
# Entrada principal
# ---------------------------------------------------------------------------

def _tracks_by_role(project: dict, info: dict) -> dict[str, list[dict]]:
    avail = {t["index"] for t in info.get("audio_tracks") or []}
    tracks = (project.get("audio") or {}).get("tracks")
    if not tracks:
        tracks = [{"index": i, "role": "game" if i == 0 else "off", "volume": 1.0} for i in sorted(avail)]
    out: dict[str, list[dict]] = {"game": [], "voice": []}
    for t in tracks:
        if t.get("index") in avail and t.get("role") in out:
            out[t["role"]].append(t)
    return out


def _fx_points(clips: list[dict]) -> list[tuple[float, float]]:
    pts = []
    for c, o0, _o1 in sequence(clips):
        if c.get("fx_t") is None or c.get("zoom", 1.0) <= 1.0 and c.get("speed", 1.0) >= 1.0:
            continue
        hit = src_to_out_in_clip(c, float(c["fx_t"]))
        pts.append((o0, o0 + (hit if hit is not None else 0.0)))
    return pts


def _prepare_workdir(workdir: Path) -> None:
    if workdir.exists():
        shutil.rmtree(workdir)
    (workdir / "fonts").mkdir(parents=True)
    for f in media.FONTS_DIR.glob("*.ttf"):
        shutil.copy2(f, workdir / "fonts" / f.name)


def build_job(project: dict, target: str, source_path: Path, workdir: Path,
              lut_path: Path | None = None) -> tuple[Job, list[dict], dict | None]:
    info = project["source"]
    export = export_settings(project)
    short = None
    if target == "main":
        clips = sanitize_clips(project.get("timeline", []), info["duration"])
        W, H, fit = main_canvas(info, export)
    else:
        short = next((s for s in project.get("shorts", []) if s.get("id") == target), None)
        if short is None:
            raise RenderError("Corte não encontrado.")
        clips = sanitize_clips(short.get("clips", []), info["duration"])
        plat = PLATFORMS.get(short.get("platform", "tiktok"), PLATFORMS["tiktok"])
        W, H, fit = plat.get("width", 1080), plat.get("height", 1920), "vertical"
    if not clips:
        raise RenderError("Nenhum clipe habilitado para renderizar.")
    rate = choose_rate(float(info.get("fps") or 30), export.get("fps", "auto"))
    lut_file = None
    if lut_path and Path(lut_path).exists() and (project.get("color") or {}).get("lut"):
        shutil.copy2(lut_path, workdir / "look.cube")
        lut_file = "look.cube"
    geo = vertical_geometry(short, info["width"], info["height"], W, H) if short else None
    hud = hud_box(project, short, info["width"], info["height"], W, H, geo) if short else None
    seq = sequence(clips)
    total = seq[-1][2] if seq else 0.0
    job = Job(project=project, info=info, source=Path(source_path).resolve(), workdir=workdir, W=W, H=H, fit=fit,
              rate=rate, export=export, encoder=media.pick_encoder(export.get("encoder", "auto")),
              short=short, tracks=_tracks_by_role(project, info), lut_file=lut_file,
              lut_mix=float((project.get("color") or {}).get("lut_mix", 1.0)), ass_file=None, hud=hud,
              geo=geo, total_out=total,
              fade_out_video=0.0 if short else float(export.get("fade_out_video", 0.5) or 0))
    return job, clips, short


def write_ass(job: Job, project: dict, short: dict | None, clips: list[dict], total: float) -> None:
    kills = project.get("kills") or []
    own_only = project.get("mode") == "cs2" and any(k.get("own") for k in kills)
    if short is not None:
        txt = overlay.build_ass({**short, "clips": clips}, job.W, job.H, kills, own_only, total)
    elif export_settings(project).get("burn_captions") and project.get("subtitles"):
        txt = overlay.build_ass({"platform": "youtube", "hook_text": "", "captions": project["subtitles"],
                                 "captions_enabled": True, "callouts": False, "clips": clips},
                                job.W, job.H, None, False, total)
    else:
        return
    (job.workdir / "overlay.ass").write_text(txt, encoding="utf-8")
    job.ass_file = "overlay.ass"


def render(project: dict, target: str, source_path: str | Path, out_path: str | Path,
           workdir: str | Path, *, cache_dir: str | Path, music_path: str | Path | None = None,
           lut_path: str | Path | None = None, progress: ProgressFn | None = None,
           cancel: threading.Event | None = None, workers: int | None = None,
           keep_workdir: bool = False) -> dict:
    """Renderiza o vídeo principal (`target="main"`) ou um corte (id do corte)."""
    workdir = Path(workdir).resolve()
    _prepare_workdir(workdir)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    job, clips, short = build_job(project, target, Path(source_path), workdir,
                                  Path(lut_path) if lut_path else None)
    export = job.export
    segs = plan_segments(clips)
    end_screen = 0.0 if short else min(20.0, max(0.0, float(export.get("end_screen", 0) or 0)))
    if end_screen > 0:
        last_c = sequence(clips)[-1][0]
        segs.append(Seg(src_start=float(last_c["end"]), src_end=float(last_c["end"]),
                        out_start=job.total_out, out_len=end_screen, still=True))
        job.fade_out_video = 0.0
    T_main = job.total_out
    T = T_main + end_screen
    write_ass(job, project, short, clips, T)

    def report(frac: float, msg: str) -> None:
        if progress:
            progress(min(1.0, max(0.0, frac)), msg)

    # Etapa 1: segmentos (em paralelo quando a máquina tem núcleos sobrando).
    nw = workers or max(1, min(3, (os.cpu_count() or 2) // 4))
    done = [0.0] * len(segs)
    lock = threading.Lock()
    weights = [max(0.05, s.out_len) for s in segs]
    total_w = sum(weights)

    def seg_progress(i: int):
        def f(x: float) -> None:
            with lock:
                done[i] = x
                frac = sum(d * w for d, w in zip(done, weights)) / total_w
            report(0.82 * frac, f"Renderizando trechos ({sum(1 for d in done if d >= 0.999)}/{len(segs)})")
        return f

    files: list[Path | None] = [None] * len(segs)
    report(0.0, "Preparando")
    if nw > 1 and len(segs) > 1:
        with ThreadPoolExecutor(nw) as ex:
            futs = {ex.submit(render_segment, job, s, i, seg_progress(i), cancel): i for i, s in enumerate(segs)}
            for fut, i in futs.items():
                files[i] = fut.result()
    else:
        for i, s in enumerate(segs):
            files[i] = render_segment(job, s, i, seg_progress(i), cancel)

    lst = workdir / "list.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in files if p), encoding="utf-8")

    # Etapa 2: mixagem e loudness.
    au = dict(project.get("audio") or {})
    has_voice = bool(job.tracks.get("voice"))
    if short is not None:
        target_lufs = float(short.get("loudness", au.get("short_loudness", -14.0)))
        fade_in, fade_out = 0.02, 0.05      # corte começa no gancho e pode rodar em loop
        kbps = PLATFORMS.get(short.get("platform", "tiktok"), {}).get("audio_kbps", 256)
    else:
        target_lufs = float(au.get("loudness", -14.0))
        fade_in, fade_out = float(au.get("fade_in", 0.15)), float(au.get("fade_out", 1.0))
        kbps = PLATFORMS["youtube"]["audio_kbps"]
    inputs = [media.ffmpeg_bin(), "-y", "-f", "concat", "-safe", "0", "-i", lst.name]
    music_input = None
    music = Path(music_path) if music_path else None
    if music and music.exists() and float(au.get("music_volume", 0) or 0) > 0:
        inputs += ["-stream_loop", "-1", "-ss", f"{max(0.0, float(au.get('music_offset', 0) or 0)):.3f}",
                   "-i", str(music.resolve())]
        music_input = 1
    sfx_inputs: dict[str, int] = {}
    events: list[tuple[str, float]] = []
    if float(au.get("sfx", 0) or 0) > 0:
        events = sfx.plan(_fx_points(clips), T_main)
        if events:
            assets = sfx.ensure_assets(cache_dir)
            nxt = 1 + (1 if music_input else 0)
            for name in sorted({e[0] for e in events}):
                inputs += ["-i", str(Path(assets[name]).resolve())]
                sfx_inputs[name] = nxt
                nxt += 1

    # Passada 1: mixagem completa (cadeias, ducking, efeitos) num arquivo intermediário,
    # medindo o loudness ao mesmo tempo. As passadas seguintes só aplicam ganho e limitador.
    txt, lab = mix_graph(au, T, has_voice, music_input, sfx_inputs, events)
    (workdir / "mix.txt").write_text(txt + f";\n[{lab}]ebur128=framelog=quiet[premix]", encoding="utf-8")
    report(0.83, "Mixando o áudio")
    err = run_ffmpeg(inputs + ["-filter_complex_script", "mix.txt", "-map", "[premix]", "-c:a", "pcm_f32le",
                               "-ar", str(SR), "-ac", "2", "premix.wav"], T,
                     lambda x: report(0.83 + 0.07 * x, "Mixando o áudio"), cancel, cwd=workdir)
    i0, _ = _parse_ebur(err)
    gain = 0.0 if i0 is None else max(-30.0, min(30.0, target_lufs - i0))

    def master(g_db: float, ceiling: float = CEILING) -> str:
        # Limitador com 4x de sobreamostragem (pega os picos entre amostras).
        f = [f"volume={g_db:.2f}dB", f"aresample={SR * 4}",
             f"alimiter=limit={ceiling:.4f}:attack=1:release=60:level=0:latency=1", f"aresample={SR}"]
        if fade_in > 0:
            f.append(f"afade=t=in:d={fade_in:.3f}")
        if fade_out > 0 and T > fade_out * 2:
            f.append(f"afade=t=out:st={T - fade_out:.3f}:d={fade_out:.3f}")
        f.append(f"atrim=duration={T:.4f}")
        return ",".join(f)

    # Passada 2: o limitador baixa um pouco o loudness quando segura muitos picos; corrige.
    if i0 is not None:
        report(0.90, "Ajustando loudness")
        err = run_ffmpeg([media.ffmpeg_bin(), "-i", "premix.wav", "-af",
                          master(gain) + ",ebur128=framelog=quiet", "-f", "null", "-"], T, None, cancel,
                         cwd=workdir)
        i1, _ = _parse_ebur(err)
        if i1 is not None and abs(i1 - target_lufs) > 0.2:
            gain = max(-30.0, min(36.0, gain + (target_lufs - i1)))

    title = project.get("name") or "Thausem"

    def mux(ceiling: float) -> None:
        cmd = [media.ffmpeg_bin(), "-y", "-f", "concat", "-safe", "0", "-i", lst.name, "-i", "premix.wav",
               "-map", "0:v", "-map", "1:a", "-af", master(gain, ceiling), "-c:v", "copy",
               "-c:a", "aac", "-b:a", f"{kbps}k", "-ar", str(SR), "-ac", "2", "-t", f"{T:.4f}",
               "-metadata", f"title={title}", "-movflags", "+faststart", str(out_path.resolve())]
        run_ffmpeg(cmd, T, lambda x: report(0.93 + 0.06 * x, "Finalizando"), cancel, cwd=workdir)

    mux(CEILING)
    li, tp = measure_file(out_path)
    # Transientes muito secos (tiros) podem passar do teto depois do AAC:
    # refaz só o áudio com o teto mais baixo (o vídeo é copiado).
    if tp is not None and tp > TRUE_PEAK_MAX:
        report(0.97, "Ajustando picos")
        mux(CEILING * 10 ** (-(tp - TRUE_PEAK_MAX + 0.3) / 20))
        li, tp = measure_file(out_path)
    if not keep_workdir:
        shutil.rmtree(workdir, ignore_errors=True)
    report(1.0, "Pronto")
    return {"path": str(out_path), "duration": round(T, 3), "width": job.W, "height": job.H,
            "fps": job.rate[0], "encoder": job.encoder, "loudness": li, "true_peak": tp,
            "target_loudness": target_lufs}


# ---------------------------------------------------------------------------
# Quadro exato (prévia)
# ---------------------------------------------------------------------------

def locate(clips: list[dict], t_out: float) -> tuple[dict, float, float] | None:
    """(clipe, instante na origem, início do clipe na saída) para um instante da saída."""
    seq = sequence(clips)
    if not seq:
        return None
    t_out = max(0.0, min(t_out, seq[-1][2] - 1e-3))
    for c, o0, o1 in seq:
        if o0 <= t_out < o1:
            rem = t_out - o0
            for p in clip_pieces(c):
                if rem <= p.out_len:
                    return c, p.start + rem * p.speed, o0
                rem -= p.out_len
            return c, c["end"], o0
    c, o0, _ = seq[-1]
    return c, c["end"], o0


def render_still(project: dict, target: str, t_out: float, source_path: str | Path, out_jpg: str | Path,
                 workdir: str | Path, lut_path: str | Path | None = None, width: int | None = None) -> Path:
    workdir = Path(workdir).resolve()
    _prepare_workdir(workdir)
    job, clips, short = build_job(project, target, Path(source_path), workdir,
                                  Path(lut_path) if lut_path else None)
    loc = locate(clips, t_out)
    if loc is None:
        raise RenderError("Nada para mostrar.")
    clip, src_t, _o0 = loc
    write_ass(job, project, short, clips, job.total_out)
    g = Graph()
    base = _video_base(g, job, job.rate[0])
    f = ["trim=end_frame=1"]
    z = zoom_at(clip, src_t)
    if z > 1.001:
        cw, ch = _even(job.W / z), _even(job.H / z)
        f += [f"crop={cw}:{ch}:(iw-ow)/2:(ih-oh)/2", f"scale={job.W}:{job.H}:flags=lanczos"]
    if job.ass_file:
        f += [f"setpts=PTS+{t_out:.4f}/TB", f"ass=filename={job.ass_file}:fontsdir=fonts"]
    if width and width < job.W:
        f.append(f"scale={_even(width)}:-2:flags=bicubic")
    v = g.one(base, f, "still")
    gfile = workdir / "still.txt"
    gfile.write_text(g.text(), encoding="utf-8")
    out_jpg = Path(out_jpg).resolve()
    cmd = [media.ffmpeg_bin(), "-y", "-v", "error", "-ss", f"{max(0.0, src_t):.4f}", "-i", str(job.source),
           "-filter_complex_script", gfile.name, "-map", f"[{v}]", "-frames:v", "1", "-q:v", "3", str(out_jpg)]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=workdir, encoding="utf-8", errors="ignore")
    shutil.rmtree(workdir, ignore_errors=True)
    if proc.returncode != 0 or not out_jpg.exists():
        raise RenderError(proc.stderr[-800:])
    return out_jpg
