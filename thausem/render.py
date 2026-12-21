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

import os
import re
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable

from . import media, overlay, sfx, transitions
from .analysis import region_rect
from .profiles import NEUTRAL_COLOR, PLATFORMS, YOUTUBE_BITRATE, get_profile
from .retime import FREEZE_SPAN, Piece, clip_pieces, freeze_hold, sequence, src_to_out_in_clip
from .transitions import DUAL, TRANSITION_DEFAULT, TRANSITIONS, joins_of

SR = 48000
CEILING = 0.80          # teto do limitador (-1,9 dBFS com sobreamostragem): sobra para o AAC
SHORT_AUDIO_XFADE = 0.15    # nos verticais a mistura de som é curta (ritmo)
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




def zoom_center(clip: dict) -> tuple[float, float]:
    return (min(1.0, max(0.0, float(clip.get("zoom_x", 0.5)))),
            min(1.0, max(0.0, float(clip.get("zoom_y", 0.5)))))


def zoom_expr(clip: dict, offset: float) -> str:
    """Zoom com curva suave: entra em `zoom_ease` s, segura, e sai no fim do clipe.

    No quadro congelado o zoom só entra (empurra a câmera até o fim do quadro)."""
    Z = max(1.0, float(clip.get("zoom", 1.0)))
    u = f"(it+{offset:.4f})"
    if clip.get("freeze"):
        hold = freeze_hold(clip)
        E = max(0.05, min(hold, float(clip.get("zoom_ease", 0.0) or 0.0) or hold * 0.6))
        return f"st(0,clip({u}/{E:.4f},0,1));1+{Z - 1:.4f}*ld(0)*ld(0)*(3-2*ld(0))"
    L = max(0.05, float(clip["end"]) - float(clip["start"]))
    E = max(0.02, min(L / 2, float(clip.get("zoom_ease", 0.12) or 0.12)))
    return (f"st(0,clip({u}/{E:.4f},0,1));st(1,clip(({L:.4f}-{u})/{E:.4f},0,1));"
            f"1+{Z - 1:.4f}*ld(0)*ld(0)*(3-2*ld(0))*ld(1)*ld(1)*(3-2*ld(1))")


def zoompan_filter(clip: dict, W: int, H: int, rate: str) -> str:
    cx, cy = zoom_center(clip)
    return (f"zoompan=z='{zoom_expr(clip, 0.0)}'"
            f":x='clip(iw*{cx:.4f}-iw/zoom/2,0,iw-iw/zoom)':y='clip(ih*{cy:.4f}-ih/zoom/2,0,ih-ih/zoom)'"
            f":d=1:s={W}x{H}:fps={rate}")


def zoom_at(clip: dict, src_t: float, out_t: float | None = None) -> float:
    """Zoom num instante (origem; no quadro congelado, segundos desde o início do quadro)."""
    Z = max(1.0, float(clip.get("zoom", 1.0)))
    if Z <= 1.0:
        return 1.0
    sm = lambda x: x * x * (3 - 2 * x)  # noqa: E731
    if clip.get("freeze"):
        hold = freeze_hold(clip)
        E = max(0.05, min(hold, float(clip.get("zoom_ease", 0.0) or 0.0) or hold * 0.6))
        return 1 + (Z - 1) * sm(min(1.0, max(0.0, (out_t or 0.0) / E)))
    L = max(0.05, float(clip["end"]) - float(clip["start"]))
    E = max(0.02, min(L / 2, float(clip.get("zoom_ease", 0.12) or 0.12)))
    u = src_t - float(clip["start"])
    a = min(1.0, max(0.0, u / E))
    b = min(1.0, max(0.0, (L - u) / E))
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
    kind: str = "clip"           # clip | freeze (quadro congelado) | end (tela final)
    media: str | None = None     # mídia importada (id na biblioteca); None = a gravação
    open_in: bool = False        # o som entra misturado com o do segmento anterior (sem rampa na borda)
    open_out: bool = False       # o som continua no segmento seguinte

    @property
    def still(self) -> bool:
        return self.kind in ("freeze", "end")

    @property
    def pieces(self) -> list[Piece]:
        return [p for _c, ps in self.items for p in ps]


def _f(v, lo: float, hi: float, default: float) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    return default if x != x else min(hi, max(lo, x))


IMAGE_MAX = 60.0        # duração máxima de uma imagem na sequência (s)
FLIPS = {"h": ["hflip"], "v": ["vflip"], "hv": ["hflip", "vflip"]}


def sanitize_clips(clips: list[dict], duration: float, audio_xfade: float = 0.0,
                   library: list[dict] | None = None) -> list[dict]:
    lib = {m["id"]: m for m in library or [] if m.get("kind") in ("video", "image")}
    out = []
    for c in clips:
        if not c.get("enabled", True):
            continue
        limit = duration
        if c.get("media"):
            med = lib.get(c["media"])
            if med is None:         # a mídia foi apagada da biblioteca
                continue
            limit = IMAGE_MAX if med["kind"] == "image" else float(med.get("duration") or 0)
        s = max(0.0, min(limit, float(c.get("start", 0))))
        common = {"volume": _f(c.get("volume", 1.0), 0.0, 2.0, 1.0), "mute": bool(c.get("mute")),
                  "transition": c.get("transition") if c.get("transition") in TRANSITIONS else "cut",
                  "transition_dur": _f(c.get("transition_dur", 0.0), 0.0, 2.0, 0.0),
                  "zoom_x": _f(c.get("zoom_x", 0.5), 0.0, 1.0, 0.5), "zoom_y": _f(c.get("zoom_y", 0.5), 0.0, 1.0, 0.5),
                  "zoom": _f(c.get("zoom", 1.0), 1.0, 3.0, 1.0),
                  "zoom_ease": _f(c.get("zoom_ease", 0.0) or 0.0, 0.0, 5.0, 0.0),
                  "bright": _f(c.get("bright", 0.0), -0.5, 0.5, 0.0), "contrast": _f(c.get("contrast", 1.0), 0.4, 2.0, 1.0),
                  "sat": _f(c.get("sat", 1.0), 0.0, 3.0, 1.0), "flip": c.get("flip") if c.get("flip") in FLIPS else "",
                  "fade_in": _f(c.get("fade_in", 0.0), 0.0, 10.0, 0.0),
                  "fade_out": _f(c.get("fade_out", 0.0), 0.0, 10.0, 0.0),
                  "_limit": limit, "_image": bool(c.get("media")) and lib[c["media"]]["kind"] == "image"}
        if c.get("freeze"):
            s = min(s, max(0.0, limit - FREEZE_SPAN))
            out.append({**c, **common, "start": s, "end": s + FREEZE_SPAN, "speed": 1.0, "ramp": 0.0,
                        "freeze": True, "hold": freeze_hold(c)})
            continue
        e = max(0.0, min(limit, float(c.get("end", 0))))
        if e - s < 0.04:
            continue
        out.append({**c, **common, "start": s, "end": e, "freeze": False,
                    "speed": 1.0 if common["_image"] else _f(c.get("speed", 1.0) or 1.0, 0.1, 8.0, 1.0),
                    "ramp": _f(c.get("ramp", 0.0) or 0.0, 0.0, 5.0, 0.0)})
    annotate_transitions(out, audio_xfade)
    for c in out:   # mistura no fim do arquivo: usa o último quadro do clipe anterior
        tin = c.get("_tin")
        if tin and tin["kind"] in DUAL and not tin["frozen"]:
            limit = tin["cont_clip"].get("_limit", duration)
            if tin["cont_t"] + tin["d"] * tin["cont_speed"] > limit - 0.05:
                tin.update(frozen=True, cont_t=max(0.0, min(tin["cont_t"], limit) - 0.06), cont_zoom=1.0)
    return out


def annotate_transitions(clips: list[dict], audio_xfade: float = 0.0) -> None:
    """Transição de entrada (`_tin`), de saída (`_tout`) e mistura de som (`_xa`) de cada clipe.

    escurecer: o clipe anterior escurece na metade do tempo e o seguinte clareia;
    flash: o clipe seguinte começa branco e volta ao normal;
    as outras: o seguinte entra por cima da continuação do anterior (a duração
    do vídeo não muda em nenhum caso).
    O som se mistura em todo corte, mesmo sem transição de imagem."""
    prev = None
    for c, o0, o1 in sequence(clips):
        c["_tin"] = c["_tout"] = c["_xa"] = None
        L = o1 - o0
        kind = c.get("transition", "cut")
        cont = None
        if prev is not None:
            pc = prev[0]
            still = bool(pc.get("freeze"))
            cont = {"cont_t": pc["start"] if still else pc["end"],
                    "cont_speed": 1.0 if still else clip_pieces(pc)[-1].speed,
                    "frozen": still, "cont_zoom": zoom_at(pc, pc["end"], freeze_hold(pc)),
                    "cont_center": zoom_center(pc), "cont_clip": pc}
        if kind in TRANSITION_DEFAULT:
            d = float(c.get("transition_dur") or 0) or TRANSITION_DEFAULT[kind]
            tin: dict = {"kind": kind, "first": prev is None}
            if prev is None:
                tin["kind"] = "flash" if kind == "flash" else "black"
                d = min(d, 0.8 * L)
            elif kind == "flash":
                d = min(d, 0.8 * L)
            elif kind == "black":
                d = min(d, L, prev[2] - prev[1])
            else:
                d = min(d, 0.6 * L)
                tin.update(cont)
            if d >= 0.04:
                tin["d"] = d
                c["_tin"] = tin
                if tin["kind"] == "black" and not tin["first"]:
                    prev[0]["_tout"] = {"kind": "black", "d": d}
        if cont is not None:
            c["_xa"] = _audio_join(prev[0], c, c["_tin"], cont, audio_xfade, L)
        prev = (c, o0, o1)


def _audio_join(pc: dict, c: dict, tin: dict | None, cont: dict, xfade: float, L: float) -> dict | None:
    """Como o som passa de um clipe para o outro: {'d', 't', 'speed', 'gain', 'clip'}."""
    if tin and tin["kind"] == "black":
        return None                 # o som abaixa junto com a imagem
    dual = bool(tin and tin["kind"] in DUAL)
    if not dual and transitions.contiguous(pc, c):
        return None                 # não há corte: o som já é contínuo
    d = min(max(xfade, tin["d"] if dual else 0.0), 0.5 * L)
    if d < 0.01:
        return None
    sp = cont["cont_speed"]
    room = (float(pc.get("_limit", 1e9)) - cont["cont_t"]) / sp - 0.05
    silent = (cont["frozen"] or pc.get("_image") or pc.get("fade_out", 0) > 0 or clip_gain(pc) <= 0 or room < 0.03)
    return {"d": d, "t": cont["cont_t"], "speed": sp, "gain": 0.0 if silent else clip_gain(pc), "clip": pc,
            "len": min(d, max(0.0, room))}


def _plain(c: dict) -> bool:
    return (abs(float(c.get("speed", 1.0)) - 1.0) < 1e-6 and float(c.get("zoom", 1.0)) <= 1.0
            and not _look_filters(c) and not c.get("fade_in") and not c.get("fade_out"))


def _look_filters(c: dict) -> list[str]:
    """Ajuste de cor e espelhamento só deste clipe."""
    f = []
    b, k, s = float(c.get("bright", 0) or 0), float(c.get("contrast", 1) or 1), float(c.get("sat", 1))
    if abs(b) > 1e-3 or abs(k - 1) > 1e-3 or abs(s - 1) > 1e-3:
        f.append(f"eq=brightness={b:.3f}:contrast={k:.3f}:saturation={s:.3f}")
    return f + FLIPS.get(c.get("flip") or "", [])


def clip_gain(c: dict) -> float:
    return 0.0 if c.get("mute") else float(c.get("volume", 1.0))


def _mergeable(a: dict, b: dict) -> bool:
    return (_plain(a) and _plain(b) and not a.get("freeze") and not b.get("freeze")
            and not a.get("media") and not b.get("media") and not b.get("_tin") and not b.get("_xa")
            and not a.get("_tout") and abs(clip_gain(a) - clip_gain(b)) < 1e-6)


def plan_segments(clips: list[dict], max_items: int = 24) -> list[Seg]:
    """Agrupa clipes vizinhos na origem (sem corte entre eles) num segmento."""
    segs: list[Seg] = []
    for c, o0, o1 in sequence(clips):
        ps = clip_pieces(c)
        if not ps:
            continue
        opened = bool(c.get("_xa") and c["_xa"]["gain"] > 0)
        med = c.get("media")
        if c.get("freeze"):
            seg = Seg(items=[(c, ps)], src_start=c["start"], src_end=c["end"], out_start=o0,
                      out_len=o1 - o0, kind="freeze", media=med)
        elif segs and segs[-1].kind == "clip" and segs[-1].media == med and not c.get("_image") \
                and abs(segs[-1].src_end - c["start"]) < 1e-3 and len(segs[-1].items) < max_items:
            seg = segs[-1]
            last = seg.items[-1]
            if _mergeable(last[0], c):
                merged = {**last[0], "end": c["end"], "_tout": c.get("_tout")}
                seg.items[-1] = (merged, [Piece(merged["start"], merged["end"], 1.0)])
            else:
                seg.items.append((c, ps))
            seg.src_end = c["end"]
            seg.out_len = o1 - seg.out_start
            continue
        else:
            seg = Seg(items=[(c, ps)], src_start=c["start"], src_end=c["end"], out_start=o0, out_len=o1 - o0,
                      media=med)
        if segs and opened:
            seg.open_in = segs[-1].open_out = True
        segs.append(seg)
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
    logo: dict | None = None
    masks: list[dict] = field(default_factory=list)       # áreas escondidas (coordenadas da gravação)
    overlays: list[dict] = field(default_factory=list)    # imagens por cima (já no tamanho final)
    library: dict[str, dict] = field(default_factory=dict)
    media_dir: Path | None = None
    image: bool = False                                   # a origem deste trabalho é uma imagem


def media_job(job: Job, media_id: str | None) -> Job:
    """O mesmo trabalho lendo de uma mídia importada (sem a correção de cor do jogo)."""
    if not media_id:
        return job
    m = job.library[media_id]
    image = m["kind"] == "image"
    info = {"hdr": False, "audio_tracks": [], "fps": job.rate[1], **(m.get("info") or {}),
            "width": m["width"], "height": m["height"]}
    fit, geo, short = job.fit, None, job.short
    if short is not None:
        short = {**short, "layout": "blur", "crop_x": 0.5, "crop_zoom": 1.0, "hud": False}
        geo = vertical_geometry(short, info["width"], info["height"], job.W, job.H)
    else:
        fit = "scale" if abs(info["width"] / max(1, info["height"]) - job.W / job.H) < 0.03 else "fitblur"
    return replace(job, info=info, source=(job.media_dir / m["file"]).resolve(), hud=None, masks=[], fit=fit, geo=geo,
                   short=short, project={**job.project, "color": {}}, lut_file=None, image=image,
                   tracks={"game": [] if image or not m.get("has_audio") else [{"index": 0, "volume": 1.0}],
                           "voice": []})


def source_args(job: Job, ss: float, length: float, audio_only: bool = False) -> list[str]:
    if job.image:
        return ["-loop", "1", "-framerate", job.rate[0], "-t", f"{length:.5f}", "-i", str(job.source)]
    return ["-ss", f"{max(0.0, ss):.5f}", "-t", f"{length:.5f}", *(["-vn"] if audio_only else []),
            "-i", str(job.source)]


def mask_graph(g: Graph, v: str, masks: list[dict], sw: int, sh: int, t0: float, t1: float) -> str:
    """Esconde áreas da gravação (nick, chat, notificação): desfoca, pixeliza ou tampa."""
    for m in masks:
        a, b = m.get("start"), m.get("end")
        a = -1.0 if a is None else float(a)
        b = 1e9 if b is None else float(b)
        if b <= t0 or a >= t1:
            continue
        x, y = min(sw - 4, _even(m["x"] * sw)), min(sh - 4, _even(m["y"] * sh))
        w, h = _even(min(sw - x, max(8, m["w"] * sw))), _even(min(sh - y, max(8, m["h"] * sh)))
        en = "" if a <= t0 and b >= t1 else f":enable='between(t,{a - t0:.4f},{b - t0:.4f})'"
        if m.get("kind") == "black":
            v = g.one(v, f"drawbox=x={x}:y={y}:w={w}:h={h}:color=black:t=fill{en}", "mk")
            continue
        p, q = g.chain(v, "split=2", "ms", 2)
        if m.get("kind") == "pixel":
            k = max(4, min(w, h) // 7)
            f = [f"crop={w}:{h}:{x}:{y}", f"scale={max(2, w // k)}:{max(2, h // k)}:flags=area",
                 f"scale={w}:{h}:flags=neighbor"]
        else:
            f = [f"crop={w}:{h}:{x}:{y}", f"gblur=sigma={max(6.0, min(w, h) * 0.16):.1f}:steps=2"]
        q = g.one(q, f, "mq")
        v = g.one([p, q], f"overlay={x}:{y}{en}", "mk")
    return v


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


def _speed_audio(speed: float, pitch: bool) -> list[str]:
    if abs(speed - 1.0) <= 1e-4:
        return []
    if speed < 1.0 and pitch:
        return [f"asetrate={SR * speed:.3f}", f"aresample={SR}"]
    return _atempo(speed)


def _video_base(g: Graph, job: Job, pre_rate: str, src: str = "0:v", t0: float = 0.0, t1: float = 0.0) -> str:
    """Do quadro da origem até a imagem final (sem os efeitos por pedaço). `t0`–`t1`: trecho da origem."""
    if job.image:
        v = g.one(src, [f"fps={pre_rate}", "scale=out_color_matrix=bt709:out_range=tv", "format=yuv420p"], "in")
    else:
        v = g.one(src, [f"fps={pre_rate}", *input_color_filters(job.info)], "in")
    if job.masks:
        v = mask_graph(g, v, job.masks, job.info["width"], job.info["height"], t0, max(t1, t0 + 0.001))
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


def _crop_zoom(job: Job, z: float, center: tuple[float, float]) -> list[str]:
    """Zoom fixo (recorte + escala) com o ponto escolhido."""
    if z <= 1.001:
        return []
    cw, ch = _even(job.W / z), _even(job.H / z)
    cx, cy = center
    x = int(min(job.W - cw, max(0, job.W * cx - cw / 2)))
    y = int(min(job.H - ch, max(0, job.H * cy - ch / 2)))
    return [f"crop={cw}:{ch}:{x}:{y}", f"scale={job.W}:{job.H}:flags=lanczos"]


class _Inputs:
    """Entradas extras do processo de um segmento (continuação do clipe anterior, logo, imagens)."""

    def __init__(self, job: Job) -> None:
        self.job = job
        self.args: list[str] = []
        self.n = 2           # 0 = origem, 1 = silêncio
        self.files: dict[str, int] = {}
        self.sources: dict[tuple, int] = {}

    def add(self, args: list[str]) -> int:
        self.args += args
        self.n += 1
        return self.n - 1

    def source_at(self, job: Job, t: float, length: float, audio_only: bool = False) -> int:
        key = (str(job.source), round(t, 5), audio_only)
        if key not in self.sources:
            self.sources[key] = self.add(source_args(job, t, length + 0.5, audio_only))
        return self.sources[key]

    def file(self, name: str) -> int:
        if name not in self.files:
            self.files[name] = self.add(["-i", name])
        return self.files[name]


def _dip_filters(c: dict, nf: int, rate: float) -> list[str]:
    """Escurecer/flash nas bordas de um clipe (em quadros da saída)."""
    f = []
    L = nf / rate
    tin, tout = c.get("_tin"), c.get("_tout")
    if tin and tin["kind"] in ("black", "flash"):
        d = tin["d"] if tin["first"] or tin["kind"] == "flash" else tin["d"] / 2
        color = "white" if tin["kind"] == "flash" else "black"
        f.append(f"fade=t=in:st=0:d={min(d, L):.4f}:color={color}")
    if tout and tout["kind"] == "black":
        d = min(tout["d"] / 2, L)
        f.append(f"fade=t=out:st={max(0.0, L - d):.4f}:d={d:.4f}:color=black")
    return f


def _transition(g: Graph, job: Job, ins: _Inputs, v: str, c: dict, nf: int) -> str:
    """Transição com as duas imagens: a continuação do clipe anterior sobre o começo deste."""
    tin = c.get("_tin")
    if not tin or tin["kind"] not in DUAL:
        return v
    out_rate_s, out_rate = job.rate
    d = tin["d"]
    nd = min(max(2, _frame(d, out_rate)), max(2, nf - 1))
    if nd >= nf:
        return v
    pc = tin["cont_clip"]
    pjob = media_job(job, pc.get("media"))
    sp = tin["cont_speed"]
    src_len = d * sp
    t = tin["cont_t"] if not pjob.image else 0.0
    idx = ins.source_at(pjob, t, src_len)
    base = _video_base(g, pjob, out_rate_s, f"{idx}:v", t, t + src_len)
    if tin["frozen"] or pjob.image:
        f = ["trim=end_frame=1", *_look_filters(pc),
             *_crop_zoom(job, tin.get("cont_zoom", 1.0), tin.get("cont_center", (0.5, 0.5))),
             f"loop=loop={nd}:size=1:start=0", f"setpts=N/({out_rate_s})/TB"]
    else:
        f = [f"trim=end={src_len + 2 / out_rate:.5f}", "setpts=PTS-STARTPTS", *_look_filters(pc)]
        if abs(sp - 1.0) > 1e-4:
            f.append(f"setpts=PTS/{sp:.5f}")
        f += [f"fps={out_rate_s}", "tpad=stop_mode=clone:stop=-1"]
    f += [f"trim=end_frame={nd}", "setpts=PTS-STARTPTS", "setsar=1", "format=yuv420p"]
    cont = g.one(base, f, "xc")
    head, rest = g.chain(v, "split=2", "xs", 2)
    head = g.one(head, [f"trim=end_frame={nd}", "setpts=PTS-STARTPTS", "setsar=1", "format=yuv420p"], "xh")
    rest = g.one(rest, [f"trim=start_frame={nd}", "setpts=PTS-STARTPTS", "setsar=1", "format=yuv420p"], "xr")
    mixed = transitions.blend(g, media.ffmpeg_bin(), tin["kind"], cont, head, job.W, job.H, nd, out_rate_s, out_rate)
    # hstack/overlay podem entregar um quadro a menos: completa com o último, senão o som sai de sincronia
    mixed = g.one(mixed, [f"fps={out_rate_s}", "tpad=stop_mode=clone:stop=3", f"trim=end_frame={nd}",
                          "setpts=PTS-STARTPTS", "setsar=1", "format=yuv420p"], "xm")
    return g.one([mixed, rest], "concat=n=2:v=1:a=0", "xo")


def _post(g: Graph, job: Job, ins: _Inputs, v: str, t0: float, total_frames: int, is_last: bool) -> str:
    """Depois dos clipes: imagens, textos (ASS), logo, fade final e formato de entrega."""
    out_rate = job.rate[1]
    t1 = t0 + total_frames / out_rate
    for o in job.overlays:
        if o["end"] <= t0 + 1e-3 or o["start"] >= t1 - 1e-3:
            continue
        a, b = o["start"] - t0, o["end"] - t0
        f = [f"loop=loop={total_frames + 2}:size=1:start=0", f"setpts=N/({job.rate[0]})/TB"]
        y = str(o["y"])
        if o["anim"] in ("fade", "slide"):
            d = min(0.25, (b - a) / 3)
            if a > -d:
                f.append(f"fade=t=in:st={a:.4f}:d={d:.4f}:alpha=1")
            if b - d < t1 - t0:
                f.append(f"fade=t=out:st={b - d:.4f}:d={d:.4f}:alpha=1")
            if o["anim"] == "slide":
                y = f"'{o['y']}+{job.H * 0.06:.1f}*(1-clip((t-{a:.4f})/{d:.4f},0,1))'"
        img = g.one(f"{ins.file(o['file'])}:v", f, "oi")
        v = g.one([v, img], f"overlay=x={o['x']}:y={y}:format=auto:eof_action=pass:"
                            f"enable='between(t,{a:.4f},{b - 0.5 / out_rate:.4f})'", "ov")
    post = []
    if job.ass_file:
        post += [f"setpts=PTS+{t0:.6f}/TB", f"ass=filename={job.ass_file}:fontsdir=fonts",
                 "setpts=PTS-STARTPTS"]
    if post:
        v = g.one(v, post, "tx")
    if job.logo:
        li = ins.file(job.logo["file"])
        v = g.one([v, f"{li}:v"], f"overlay={job.logo['x']}:{job.logo['y']}:format=auto", "lg")
    post = []
    if job.fade_out_video > 0 and is_last:
        d = min(job.fade_out_video, total_frames / out_rate)
        post.append(f"fade=t=out:st={total_frames / out_rate - d:.4f}:d={d:.4f}")
    post.append("format=yuv420p")
    return g.one(v, post, "vout")


def _stem_source(g: Graph, job: Job, stem: str, inp: int) -> str | None:
    tracks = job.tracks.get(stem) or []
    if not tracks:
        return None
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
        ins.append(g.one(f"{inp}:a:{tr['index']}", f, f"{stem}_t"))
    return ins[0] if len(ins) == 1 else g.one(ins, f"amix=inputs={len(ins)}:normalize=0", f"{stem}_mix")


@dataclass
class _APiece:
    piece: Piece
    gain: float
    tin: dict | None = None      # transição no começo deste pedaço
    tout: dict | None = None     # transição no fim
    edge_in: float = 0.0         # rampa curta na emenda com o pedaço anterior (s)
    edge_out: float = 0.0
    xa: dict | None = None       # mistura com a continuação do clipe anterior


def _audio_pieces(seg: Seg) -> list[_APiece]:
    """Pedaços de áudio: mesma velocidade e volume, sem transição no meio, unidos."""
    out: list[_APiece] = []
    for c, ps in seg.items:
        gain = clip_gain(c)
        for j, p in enumerate(ps):
            tin = c.get("_tin") if j == 0 else None
            xa = c.get("_xa") if j == 0 else None
            tout = c.get("_tout") if j == len(ps) - 1 else None
            if out and abs(out[-1].piece.end - p.start) < 1e-6 and abs(out[-1].piece.speed - p.speed) < 1e-6 \
                    and abs(out[-1].gain - gain) < 1e-6 and not tin and not xa and not out[-1].tout:
                prev = out[-1]
                prev.piece = Piece(prev.piece.start, p.end, p.speed)
                prev.tout = tout
            else:
                # Emenda sem transição: volume diferente pede uma rampa curta (12 ms); velocidade
                # diferente (rampa de câmera lenta) deixa a onda descontínua: 3 ms tiram o clique.
                edge = 0.0
                if out and not tin and not xa and not out[-1].tout:
                    if abs(out[-1].gain - gain) > 1e-6:
                        edge = 0.012
                    elif abs(out[-1].piece.speed - p.speed) > 1e-6 or abs(out[-1].piece.end - p.start) > 1e-6:
                        edge = 0.003
                    out[-1].edge_out = max(out[-1].edge_out, edge)
                out.append(_APiece(p, gain, tin, tout, edge_in=edge, xa=xa))
    return out


def _tail(g: Graph, job: Job, ins: _Inputs, stem: str, xa: dict, n: int, pitch: bool) -> str | None:
    """O som do clipe anterior continuando depois do corte e sumindo em `n` amostras."""
    if xa["gain"] <= 0:
        return None
    pjob = media_job(job, xa["clip"].get("media"))
    if not pjob.tracks.get(stem):
        return None
    idx = ins.source_at(pjob, xa["t"], xa["len"] * xa["speed"], audio_only=True)
    src = _stem_source(g, pjob, stem, idx)
    f = [f"atrim=end={xa['len'] * xa['speed']:.5f}", "asetpts=PTS-STARTPTS", *_speed_audio(xa["speed"], pitch),
         "apad", f"atrim=end_sample={n}", "asetpts=PTS-STARTPTS"]
    if abs(xa["gain"] - 1.0) > 1e-4:
        f.append(f"volume={xa['gain']:.4f}")
    f.append(f"afade=t=out:d={min(xa['len'], n / SR):.4f}:curve=qsin")
    return g.one(src, f, f"{stem}_xc")


def _clip_fades(seg: Seg) -> str:
    """Expressão de volume com os fades de som de cada clipe (tempo relativo ao segmento)."""
    parts, t = [], 0.0
    for c, ps in seg.items:
        L = sum(p.out_len for p in ps)
        fi, fo = min(float(c.get("fade_in") or 0), L), min(float(c.get("fade_out") or 0), L)
        if fi > 0.01:
            parts.append(f"if(between(t,{t:.4f},{t + fi:.4f}),(t-{t:.4f})/{fi:.4f},1)")
        if fo > 0.01:
            parts.append(f"if(between(t,{t + L - fo:.4f},{t + L + 0.05:.4f}),max(0,({t + L:.4f}-t)/{fo:.4f}),1)")
        t += L
    return "*".join(parts)


def segment_graph(job: Job, seg: Seg) -> tuple[str, str, list[str], int, int, list[str]]:
    """Filtergraph de um segmento: (texto, vídeo, áudios, quadros, amostras, entradas extras)."""
    g = Graph()
    main_job = job
    job = media_job(job, seg.media)
    ins = _Inputs(job)
    out_rate_s, out_rate = job.rate
    src_rate_s, src_rate = media.output_rate(job.info.get("fps") or 30, 240)
    min_speed = min(p.speed for p in seg.pieces)
    pre_s, pre = (src_rate_s, src_rate) if (src_rate > out_rate + 0.5 and min_speed < 0.999) \
        else (out_rate_s, out_rate)
    base = _video_base(g, job, pre_s, "0:v", seg.src_start, seg.src_end)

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
        f = [f"trim=start={a:.5f}:end={b:.5f}", "setpts=PTS-STARTPTS", *_look_filters(c)]
        if c.get("zoom", 1.0) > 1.0:
            f.append(zoompan_filter(c, job.W, job.H, pre_s))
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
              "setpts=PTS-STARTPTS", *_dip_filters(c, nf, out_rate)]
        vo = g.one(vi, f, "vp")
        vouts.append(_transition(g, main_job, ins, vo, c, nf))
    v = g.one(vouts, f"concat=n={n}:v=1:a=0", "vc") if n > 1 else vouts[0]
    total_frames = frames[-1] - frames[0]
    vlabel = _post(g, job, ins, v, frames[0] / out_rate, total_frames,
                   frames[-1] >= _frame(job.total_out, out_rate))

    # Áudio: cada pedaço com o número exato de amostras.
    apieces = _audio_pieces(seg)
    bounds = [seg.out_start]
    for ap in apieces:
        bounds.append(bounds[-1] + ap.piece.out_len)
    samples = [_sample(x) for x in bounds]
    # O total de amostras segue a contagem de quadros (vídeo e áudio terminam juntos).
    samples[-1] = _sample(frames[-1] / out_rate)
    samples[0] = _sample(frames[0] / out_rate)
    total_samples = samples[-1] - samples[0]
    m = len(apieces)
    pitch = job.export.get("slowmo_audio", "pitch") == "pitch"
    fades = _clip_fades(seg)
    alabels = []
    for stem in ("game", "voice"):
        src = _stem_source(g, job, stem, 0)
        if src is None:
            lab = g.one("1:a", [f"atrim=end_sample={total_samples}"], f"{stem}_null")
            xa = seg.items[0][0].get("_xa")
            tail = _tail(g, main_job, ins, stem, xa, max(1, _sample(min(xa["d"], total_samples / SR))), pitch) \
                if xa else None
            if tail:        # imagem ou mídia sem som: o som do clipe anterior ainda termina por cima
                lab = g.one([lab, tail], "amix=inputs=2:duration=first:normalize=0:dropout_transition=0", f"{stem}_xm")
            alabels.append(lab)
            continue
        a_ins = g.chain(src, f"asplit={m}", f"{stem}_s", m) if m > 1 else [src]
        a_outs = []
        for k, (ap, ai) in enumerate(zip(apieces, a_ins)):
            p = ap.piece
            a, b = p.start - seg.src_start, p.end - seg.src_start
            ns = max(1, samples[k + 1] - samples[k])
            L = ns / SR
            f = [f"atrim=start={a:.5f}:end={b:.5f}", "asetpts=PTS-STARTPTS", *_speed_audio(p.speed, pitch),
                 "apad", f"atrim=end_sample={ns}", "asetpts=PTS-STARTPTS"]
            if abs(ap.gain - 1.0) > 1e-4:
                f.append(f"volume={ap.gain:.4f}")
            if ap.tin and ap.tin["kind"] == "black":
                d = ap.tin["d"] if ap.tin["first"] else ap.tin["d"] / 2
                f.append(f"afade=t=in:d={min(d, L):.4f}:curve=qsin:silence=0.25")
            elif ap.xa:
                f.append(f"afade=t=in:d={min(ap.xa['d'], L):.4f}:curve=qsin")
            elif ap.edge_in:
                f.append(f"afade=t=in:d={ap.edge_in:.3f}")
            if ap.tout and ap.tout["kind"] == "black":
                d = min(ap.tout["d"] / 2, L)
                f.append(f"afade=t=out:st={max(0.0, L - d):.4f}:d={d:.4f}:curve=qsin:silence=0.25")
            elif ap.edge_out:
                f.append(f"afade=t=out:st={max(0.0, L - ap.edge_out):.4f}:d={ap.edge_out:.3f}")
            lab = g.one(ai, f, f"{stem}_p")
            tail = _tail(g, main_job, ins, stem, ap.xa, max(1, _sample(min(ap.xa["d"], L))), pitch) if ap.xa else None
            if tail:
                lab = g.one([lab, tail], ["amix=inputs=2:duration=first:normalize=0:dropout_transition=0",
                                          "apad", f"atrim=end_sample={ns}", "asetpts=PTS-STARTPTS"], f"{stem}_xm")
            a_outs.append(lab)
        a = g.one(a_outs, f"concat=n={m}:v=0:a=1", f"{stem}_c") if m > 1 else a_outs[0]
        d = 0.008
        T = total_samples / SR
        f = ["asetnsamples=n=240:p=0", f"volume='{fades}':eval=frame"] if fades else []
        # Rampa mínima nas bordas (sem ela, estala); onde o som segue no outro segmento, não precisa.
        f += [] if seg.open_in else [f"afade=t=in:d={d}"]
        f += [] if seg.open_out else [f"afade=t=out:st={max(0.0, T - d):.5f}:d={d}"]
        a = g.one(a, f or "anull", f"{stem}_out")
        alabels.append(a)
    return g.text(), vlabel, alabels, total_frames, total_samples, ins.args


def still_graph(job: Job, seg: Seg) -> tuple[str, str, list[str], int, int, list[str]]:
    """Quadro parado: congelado (com zoom opcional) ou a tela final (desfocada e escurecida)."""
    g = Graph()
    main_job = job
    job = media_job(job, seg.media)
    ins = _Inputs(job)
    out_rate_s, out_rate = job.rate
    f0, f1 = _frame(seg.out_start, out_rate), _frame(seg.out_start + seg.out_len, out_rate)
    s0, s1 = _sample(f0 / out_rate), _sample(f1 / out_rate)
    nf, ns = max(1, f1 - f0), max(1, s1 - s0)
    base = _video_base(g, job, out_rate_s, "0:v", seg.src_start, seg.src_end)
    clip = seg.items[0][0] if seg.items else None
    f = ["trim=end_frame=1", *(_look_filters(clip) if clip else [])]
    if seg.kind == "end":
        f += ["gblur=sigma=14", "eq=brightness=-0.12:saturation=0.9"]
    f += [f"loop=loop={nf}:size=1:start=0", f"setpts=N/({out_rate_s})/TB", f"trim=end_frame={nf}"]
    if clip is not None:
        if clip.get("zoom", 1.0) > 1.0:
            f.append(zoompan_filter(clip, job.W, job.H, out_rate_s))
            f += [f"trim=end_frame={nf}", "setpts=PTS-STARTPTS"]
        f += _dip_filters(clip, nf, out_rate)
    v = g.one(base, f, "st")
    if clip is not None:
        v = _transition(g, main_job, ins, v, clip, nf)
    v = _post(g, job, ins, v, f0 / out_rate, nf, f1 >= _frame(job.total_out, out_rate))
    a = g.chain("1:a", [f"atrim=end_sample={ns}", "asplit=2"], "null", 2)
    xa = clip.get("_xa") if clip else None
    if xa:      # o som do lance termina por cima do quadro congelado
        pitch = job.export.get("slowmo_audio", "pitch") == "pitch"
        for i, stem in enumerate(("game", "voice")):
            tail = _tail(g, main_job, ins, stem, xa, max(1, _sample(min(xa["d"], ns / SR))), pitch)
            if tail:
                a[i] = g.one([a[i], tail], "amix=inputs=2:duration=first:normalize=0:dropout_transition=0", f"{stem}_xm")
    return g.text(), v, a, nf, ns, ins.args


def render_segment(job: Job, seg: Seg, index: int, progress: Callable[[float], None] | None,
                   cancel: threading.Event | None) -> Path:
    if seg.still:
        graph, vl, als, nf, ns, extra = still_graph(job, seg)
        ss = max(0.0, seg.src_start - 0.05) if seg.kind == "end" else seg.src_start
        tt = 1.0
    else:
        graph, vl, als, nf, ns, extra = segment_graph(job, seg)
        ss = seg.src_start
        tt = seg.src_end - seg.src_start + 0.6
    name = f"seg_{index:04d}.mkv"
    gfile = job.workdir / f"seg_{index:04d}.txt"
    gfile.write_text(graph, encoding="utf-8")
    cmd = [media.ffmpeg_bin(), "-y", *source_args(media_job(job, seg.media), ss, tt),
           "-f", "lavfi", "-i", f"anullsrc=r={SR}:cl=stereo", *extra, "-filter_complex_script", gfile.name, "-map", f"[{vl}]"]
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
              sfx_events: list[tuple[str, float, float]],
              narration: list[tuple[int, float, float]] | None = None) -> tuple[str, str]:
    """Mixagem antes do ganho final: jogo, voz, narração, música com ducking e efeitos.

    `narration`: (entrada, início, ganho). Entra junto da voz: o jogo e a música abaixam."""
    g = Graph()
    duck = min(2.0, max(0.0, float(au.get("ducking", 1.0) or 0)))
    music = music_input is not None and float(au.get("music_volume", 0) or 0) > 0
    game = g.one("0:a:0", _game_chain(au), "g")
    voice = g.one("0:a:1", _voice_chain(au), "v") if has_voice else None
    if narration:
        labs = []
        for idx, t, gain in narration:
            ms = int(round(t * 1000))
            labs.append(g.one(f"{idx}:a:0", [f"aresample={SR}", "aformat=sample_fmts=fltp:channel_layouts=stereo",
                                             f"volume={gain:.3f}", f"adelay={ms}|{ms}"], "nr"))
        nar = g.one(labs, f"amix=inputs={len(labs)}:normalize=0", "nr") if len(labs) > 1 else labs[0]
        nar = g.one(nar, [*_voice_chain({**au, "voice_volume": 1.0}), "apad", f"atrim=duration={T:.4f}"], "nv")
        voice = nar if voice is None else g.one(
            [voice, nar], "amix=inputs=2:duration=first:normalize=0:dropout_transition=0", "vv")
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
    if sfx_events:
        by_name: dict[str, list[tuple[float, float]]] = {}
        for nm, t, gain in sfx_events:
            by_name.setdefault(nm, []).append((t, gain))
        fx_labels = []
        for nm, items in by_name.items():
            src = f"{sfx_inputs[nm]}:a"
            outs = g.chain(src, f"asplit={len(items)}", "fs", len(items)) if len(items) > 1 else [src]
            for o, (t, gain) in zip(outs, items):
                ms = int(round(t * 1000))
                fx_labels.append(g.one(o, [f"aresample={SR}", "aformat=sample_fmts=fltp:channel_layouts=stereo",
                                           f"volume={gain:.3f}", f"adelay={ms}|{ms}"], "fd"))
        fx = g.one(fx_labels, f"amix=inputs={len(fx_labels)}:normalize=0", "fx") \
            if len(fx_labels) > 1 else fx_labels[0]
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


def sfx_events(project: dict, short: dict | None, clips: list[dict], T_main: float,
               T: float) -> list[tuple[str, float, float]]:
    """(efeito, início na saída, ganho): automáticos (zoom/câmera lenta) e os colocados à mão."""
    au = project.get("audio") or {}
    sv = float(au.get("sfx", 0) or 0)
    events = [(n, t, sv) for n, t in sfx.plan(_fx_points(clips), T_main)] if sv > 0 else []
    marks = (short if short is not None else project).get("sfx_marks") or []
    for m in marks:
        name = m.get("name")
        if name not in sfx.SOUNDS:      # narração e sons próprios: ver narration_marks
            continue
        t = float(m.get("t", 0)) - sfx.LEAD.get(name, 0.0)
        gain = min(2.0, max(0.0, float(m.get("volume", 1.0))))
        if gain > 0 and -sfx.LEAD.get(name, 0.0) <= t < T:
            events.append((name, max(0.0, t), gain))
    events.sort(key=lambda e: e[1])
    return events


def sound_marks(project: dict, short: dict | None, T: float) -> list[dict]:
    """Narrações e sons próprios (biblioteca) desta sequência: {'media', 't', 'gain', 'voice'}."""
    lib = {m["id"]: m for m in project.get("library") or []}
    out = []
    for m in (short if short is not None else project).get("sfx_marks") or []:
        med = lib.get(m.get("media"))
        t, gain = float(m.get("t", 0)), min(2.0, max(0.0, float(m.get("volume", 1.0))))
        if med and med.get("has_audio") and gain > 0 and 0 <= t < T:
            out.append({"media": med, "t": t, "gain": gain, "voice": bool(m.get("voice"))})
    return sorted(out, key=lambda x: x["t"])


LOGO_POSITIONS = ("tl", "tr", "bl", "br")


def logo_box(project: dict, short: dict | None, W: int, H: int) -> dict | None:
    """Tamanho e posição do logo (respeita a área da interface nos verticais)."""
    lg = project.get("logo") or {}
    if not lg.get("file") or not lg.get("enabled", True):
        return None
    if (short is None and not lg.get("main", True)) or (short is not None and not lg.get("shorts", True)):
        return None
    base = min(W, H)
    lw = _even(base * min(0.5, max(0.04, float(lg.get("size", 0.14)))))
    ar = float(lg.get("height", 1) or 1) / max(1.0, float(lg.get("width", 1) or 1))
    lh = max(2, _even(lw * ar))
    m = int(base * 0.035)
    top, left, right, bottom = m, m, W - lw - m, H - lh - m
    if short is not None:
        plat = PLATFORMS.get(short.get("platform", "tiktok"), PLATFORMS["tiktok"])
        top = int(H * plat.get("safe_top", 0.08)) + m
        bottom = H - int(H * plat.get("safe_bottom", 0.15)) - lh - m
        right = W - int(W * plat.get("safe_right", 0.0)) - lw - m
    pos = lg.get("pos") if lg.get("pos") in LOGO_POSITIONS else "tr"
    return {"x": left if pos[1] == "l" else right, "y": top if pos[0] == "t" else bottom, "w": lw, "h": lh,
            "opacity": min(1.0, max(0.05, float(lg.get("opacity", 0.85))))}


def prepare_logo(job: Job, project: dict, logo_path: Path | None) -> dict | None:
    if not logo_path or not Path(logo_path).exists():
        return None
    box = logo_box(project, job.short, job.W, job.H)
    if box is None:
        return None
    out = job.workdir / "logo.png"
    proc = subprocess.run([media.ffmpeg_bin(), "-y", "-v", "error", "-i", str(Path(logo_path).resolve()), "-vf",
                           f"scale={box['w']}:{box['h']}:flags=lanczos,format=rgba,"
                           f"colorchannelmixer=aa={box['opacity']:.3f}", "-frames:v", "1", str(out)],
                          capture_output=True, text=True, encoding="utf-8", errors="ignore")
    if proc.returncode != 0 or not out.exists():
        raise RenderError(f"Não consegui usar o logo: {proc.stderr[-300:]}")
    return {**box, "file": "logo.png"}


OVERLAY_ANIMS = ("none", "fade", "slide")


def prepare_overlays(job: Job, project: dict) -> list[dict]:
    """Imagens por cima do vídeo, já no tamanho e na opacidade finais (como o logo)."""
    out = []
    for i, o in enumerate((job.short if job.short is not None else project).get("overlays") or []):
        m = job.library.get(o.get("media"))
        if not m or m.get("kind") != "image" or not job.media_dir:
            continue
        w = _even(job.W * min(1.5, max(0.03, float(o.get("w", 0.3)))))
        h = max(2, _even(w * m["height"] / max(1, m["width"])))
        name = f"ov_{i}.png"
        proc = subprocess.run([media.ffmpeg_bin(), "-y", "-v", "error", "-i", str((job.media_dir / m["file"]).resolve()),
                               "-vf", f"scale={w}:{h}:flags=lanczos,format=rgba,"
                               f"colorchannelmixer=aa={min(1.0, max(0.05, float(o.get('opacity', 1.0)))):.3f}",
                               "-frames:v", "1", str(job.workdir / name)],
                              capture_output=True, text=True, encoding="utf-8", errors="ignore")
        if proc.returncode != 0:
            raise RenderError(f"Não consegui usar a imagem {m.get('name')}: {proc.stderr[-300:]}")
        x = int(job.W * min(1.0, max(0.0, float(o.get("x", 0.5)))) - w / 2)
        y = int(job.H * min(1.0, max(0.0, float(o.get("y", 0.5)))) - h / 2)
        out.append({"file": name, "x": x, "y": y, "w": w, "h": h, "start": float(o.get("start", 0)),
                    "end": float(o.get("end", 0)), "anim": o.get("anim") if o.get("anim") in OVERLAY_ANIMS else "fade"})
    return out


def _prepare_workdir(workdir: Path) -> None:
    if workdir.exists():
        shutil.rmtree(workdir)
    (workdir / "fonts").mkdir(parents=True)
    for f in media.FONTS_DIR.glob("*.ttf"):
        shutil.copy2(f, workdir / "fonts" / f.name)


def build_job(project: dict, target: str, source_path: Path, workdir: Path, lut_path: Path | None = None,
              logo_path: Path | None = None,
              media_dir: Path | None = None) -> tuple[Job, list[dict], dict | None]:
    info = project["source"]
    export = export_settings(project)
    short = None
    joins, library = joins_of(project), project.get("library") or []
    if target == "main":
        clips = sanitize_clips(project.get("timeline", []), info["duration"], joins["audio"], library)
        W, H, fit = main_canvas(info, export)
    else:
        short = next((s for s in project.get("shorts", []) if s.get("id") == target), None)
        if short is None:
            raise RenderError("Corte não encontrado.")
        clips = sanitize_clips(short.get("clips", []), info["duration"], min(joins["audio"], SHORT_AUDIO_XFADE), library)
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
    job.library = {m["id"]: m for m in library}
    job.media_dir = Path(media_dir) if media_dir else None
    job.masks = [m for m in project.get("masks") or [] if m.get("enabled", True) and m.get("w") and m.get("h")]
    job.overlays = prepare_overlays(job, project)
    job.logo = prepare_logo(job, project, logo_path)
    return job, clips, short


def write_ass(job: Job, project: dict, short: dict | None, clips: list[dict], total: float) -> None:
    kills = project.get("kills") or []
    own_only = project.get("mode") == "cs2" and any(k.get("own") for k in kills)
    if short is not None:
        txt = overlay.build_ass({**short, "clips": clips}, job.W, job.H, kills, own_only, total)
    else:
        burn = bool(export_settings(project).get("burn_captions") and project.get("subtitles"))
        if not burn and not project.get("texts"):
            return
        txt = overlay.build_ass({"platform": "youtube", "hook_text": "", "captions": project.get("subtitles") or [],
                                 "captions_enabled": burn, "callouts": False, "clips": clips,
                                 "texts": project.get("texts") or []},
                                job.W, job.H, None, False, total)
    (job.workdir / "overlay.ass").write_text(txt, encoding="utf-8")
    job.ass_file = "overlay.ass"


def render(project: dict, target: str, source_path: str | Path, out_path: str | Path,
           workdir: str | Path, *, cache_dir: str | Path, music_path: str | Path | None = None,
           lut_path: str | Path | None = None, logo_path: str | Path | None = None,
           media_dir: str | Path | None = None, progress: ProgressFn | None = None,
           cancel: threading.Event | None = None, workers: int | None = None,
           keep_workdir: bool = False) -> dict:
    """Renderiza o vídeo principal (`target="main"`) ou um corte (id do corte)."""
    workdir = Path(workdir).resolve()
    _prepare_workdir(workdir)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    job, clips, short = build_job(project, target, Path(source_path), workdir,
                                  Path(lut_path) if lut_path else None, Path(logo_path) if logo_path else None,
                                  Path(media_dir) if media_dir else None)
    export = job.export
    segs = plan_segments(clips)
    end_screen = 0.0 if short else min(20.0, max(0.0, float(export.get("end_screen", 0) or 0)))
    if end_screen > 0:
        last_c = sequence(clips)[-1][0]
        segs.append(Seg(src_start=float(last_c["end"]), src_end=float(last_c["end"]), media=last_c.get("media"),
                        out_start=job.total_out, out_len=end_screen, kind="end"))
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
    events = sfx_events(project, short, clips, T_main, T)
    nxt = 1 + (1 if music_input else 0)
    if events:
        assets = sfx.ensure_assets(cache_dir)
        for name in sorted({e[0] for e in events}):
            inputs += ["-i", str(Path(assets[name]).resolve())]
            sfx_inputs[name] = nxt
            nxt += 1

    narration: list[tuple[int, float, float]] = []
    for m in sound_marks(project, short, T) if job.media_dir else []:
        inputs += ["-i", str((job.media_dir / m["media"]["file"]).resolve())]
        if m["voice"]:
            narration.append((nxt, m["t"], m["gain"]))
        else:
            sfx_inputs[f"own{nxt}"] = nxt
            events.append((f"own{nxt}", m["t"], m["gain"]))
        nxt += 1

    # Passada 1: mixagem completa (cadeias, ducking, efeitos) num arquivo intermediário,
    # medindo o loudness ao mesmo tempo. As passadas seguintes só aplicam ganho e limitador.
    txt, lab = mix_graph(au, T, has_voice, music_input, sfx_inputs, events, narration)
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

    ceiling = CEILING
    mux(ceiling)
    li, tp = measure_file(out_path)
    # Transientes muito secos (tiros) podem passar do teto depois do AAC: refaz só o
    # áudio com o teto mais baixo (o vídeo é copiado), até duas vezes.
    for _ in range(2):
        if tp is None or tp <= TRUE_PEAK_MAX:
            break
        report(0.97, "Ajustando picos")
        ceiling *= 10 ** (-(tp - TRUE_PEAK_MAX + 0.3) / 20)
        mux(ceiling)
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


def dip_at(clip: dict, u: float, L: float) -> tuple[float, str]:
    """Opacidade (0–1) e cor do escurecer/flash `u` segundos depois do início do clipe."""
    tin, tout = clip.get("_tin"), clip.get("_tout")
    if tin and tin["kind"] in ("black", "flash"):
        d = tin["d"] if tin["first"] or tin["kind"] == "flash" else tin["d"] / 2
        if u < d:
            return 1 - u / d, "white" if tin["kind"] == "flash" else "black"
    if tout and tout["kind"] == "black":
        d = tout["d"] / 2
        if u > L - d:
            return min(1.0, (u - (L - d)) / d), "black"
    return 0.0, "black"


def render_still(project: dict, target: str, t_out: float, source_path: str | Path, out_jpg: str | Path,
                 workdir: str | Path, lut_path: str | Path | None = None, width: int | None = None,
                 logo_path: str | Path | None = None, media_dir: str | Path | None = None) -> Path:
    workdir = Path(workdir).resolve()
    _prepare_workdir(workdir)
    job, clips, short = build_job(project, target, Path(source_path), workdir,
                                  Path(lut_path) if lut_path else None, Path(logo_path) if logo_path else None,
                                  Path(media_dir) if media_dir else None)
    loc = locate(clips, t_out)
    if loc is None:
        raise RenderError("Nada para mostrar.")
    clip, src_t, o0 = loc
    seq = {id(c): (a, b) for c, a, b in sequence(clips)}
    c0, c1 = seq.get(id(clip), (o0, o0 + 1))
    t_out = max(0.0, min(t_out, job.total_out - 1e-3))
    write_ass(job, project, short, clips, job.total_out)
    g = Graph()
    mjob = media_job(job, clip.get("media"))
    ins = _Inputs(job)
    ins.n = 1       # aqui não há a entrada de silêncio
    base = _video_base(g, mjob, job.rate[0], "0:v", src_t, src_t)
    v = g.one(base, ["trim=end_frame=1", *_look_filters(clip),
                     *_crop_zoom(job, zoom_at(clip, src_t, t_out - o0), zoom_center(clip))], "still")
    tin, u = clip.get("_tin"), t_out - c0
    if tin and tin["kind"] in DUAL and u < tin["d"]:
        # No meio de uma transição: mistura os dois quadros como no vídeo final.
        rate_s, rate = job.rate
        nd = max(2, _frame(tin["d"], rate))
        k = min(nd - 1, _frame(u, rate))
        pc = tin["cont_clip"]
        pjob = media_job(job, pc.get("media"))
        t = tin["cont_t"] + (0.0 if tin["frozen"] else u * tin["cont_speed"])
        idx = ins.source_at(pjob, t, 0.5)
        cont = _video_base(g, pjob, rate_s, f"{idx}:v", t, t)
        hold = [f"loop=loop={nd}:size=1:start=0", f"setpts=N/({rate_s})/TB", f"trim=end_frame={nd}", "setsar=1",
                "format=yuv420p"]
        cont = g.one(cont, ["trim=end_frame=1", *_look_filters(pc),
                            *_crop_zoom(job, tin.get("cont_zoom", 1.0), tin.get("cont_center", (0.5, 0.5))), *hold], "xc")
        mixed = transitions.blend(g, media.ffmpeg_bin(), tin["kind"], cont, g.one(v, hold, "xh"), job.W, job.H, nd,
                                  rate_s, rate)
        v = g.one(mixed, ["tpad=stop_mode=clone:stop=3", f"trim=start_frame={k}:end_frame={k + 1}",
                          "setpts=PTS-STARTPTS"], "still")
    alpha, color = dip_at(clip, u, c1 - c0)
    if alpha > 0.004:
        # Mesma conta do filtro fade do vídeo final (o drawbox com transparência apaga a cor em 4:2:0).
        k, y0 = 1 - alpha, 235 if color == "white" else 16
        v = g.one(v, [f"lutyuv=y='{y0}+(val-{y0})*{k:.4f}':u='128+(val-128)*{k:.4f}':v='128+(val-128)*{k:.4f}'"], "still")
    for o in job.overlays:
        if not o["start"] <= t_out < o["end"]:
            continue
        d = min(0.25, (o["end"] - o["start"]) / 3)
        a, y = 1.0, o["y"]
        if o["anim"] != "none":
            a = min(1.0, (t_out - o["start"]) / d, (o["end"] - t_out) / d)
        if o["anim"] == "slide":
            y = int(y + job.H * 0.06 * (1 - min(1.0, (t_out - o["start"]) / d)))
        img = g.one(f"{ins.file(o['file'])}:v", f"colorchannelmixer=aa={a:.3f}", "oi")
        v = g.one([v, img], f"overlay={o['x']}:{y}:format=auto", "ov")
    if job.ass_file:
        v = g.one(v, [f"setpts=PTS+{t_out:.4f}/TB", f"ass=filename={job.ass_file}:fontsdir=fonts"], "tx")
    if job.logo:
        v = g.one([v, f"{ins.file(job.logo['file'])}:v"], f"overlay={job.logo['x']}:{job.logo['y']}:format=auto", "lg")
    if width and width < job.W:
        v = g.one(v, f"scale={_even(width)}:-2:flags=bicubic", "sc")
    gfile = workdir / "still.txt"
    gfile.write_text(g.text(), encoding="utf-8")
    out_jpg = Path(out_jpg).resolve()
    cmd = [media.ffmpeg_bin(), "-y", "-v", "error", *source_args(mjob, src_t, 1.0), *ins.args,
           "-filter_complex_script", gfile.name, "-map", f"[{v}]", "-frames:v", "1", "-q:v", "3", str(out_jpg)]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=workdir, encoding="utf-8", errors="ignore")
    shutil.rmtree(workdir, ignore_errors=True)
    if proc.returncode != 0 or not out_jpg.exists():
        raise RenderError(proc.stderr[-800:])
    return out_jpg
