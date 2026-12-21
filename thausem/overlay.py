"""Textos sobre o vídeo (gancho, legendas palavra a palavra, contador de abates e
textos livres do usuário) em ASS.

O ASS é desenhado pelo libass (filtro `ass` do FFmpeg) com a fonte embutida
(Anton, licença OFL), com contorno e sombra, respeitando a área segura de
cada plataforma (a interface do app cobre o topo, a base e a lateral direita).
"""

from __future__ import annotations

import re
import unicodedata

from .profiles import PLATFORMS
from .retime import sequence, src_to_out_in_clip

FONT = "Anton"


def clean_text(text: str) -> str:
    """Remove emoji/símbolos que o libass não desenha e caracteres de controle do ASS."""
    out = []
    for ch in text or "":
        cat = unicodedata.category(ch)
        o = ord(ch)
        if (o >= 0x2190 and cat.startswith("S")) or 0xFE00 <= o <= 0xFE0F or o in (0x200D, 0x20E3):
            continue
        if cat in ("Cs", "Co", "Cc"):
            continue
        out.append(ch)
    s = "".join(out).replace("{", "(").replace("}", ")").replace("\\", "/")
    return re.sub(r"\s+", " ", s).strip()


def ts(t: float) -> str:
    t = max(0.0, t)
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _header(W: int, H: int, plat: dict) -> str:
    if H >= W:   # vertical: textos grandes, fora das áreas cobertas pelo app
        top = int(H * (plat.get("safe_top", 0.08) + 0.035))
        bottom = int(H * (plat.get("safe_bottom", 0.15) + 0.07))
        side = int(W * 0.07)
        right = int(W * plat.get("safe_right", 0.0)) + side
        hook, cap, call = int(W * 0.125), int(W * 0.10), int(W * 0.20)
    else:        # 16:9: legenda menor, perto da base
        top, bottom = int(H * 0.06), int(H * 0.08)
        side = right = int(W * 0.08)
        hook, cap, call = int(H * 0.09), int(H * 0.062), int(H * 0.14)
    return f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Hook,{FONT},{hook},&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,0,0,0,0,100,100,1,0,1,{max(4, hook // 14)},{max(2, hook // 30)},8,{side},{side},{top},1
Style: Caption,{FONT},{cap},&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,0,0,0,0,100,100,1,0,1,{max(4, cap // 13)},{max(2, cap // 30)},2,{side},{right},{bottom},1
Style: Callout,{FONT},{call},&H0000D7FF,&H0000D7FF,&H00000000,&H96000000,0,0,0,0,100,100,2,0,1,{max(5, call // 12)},{max(2, call // 28)},5,{side},{right},0,1
Style: TxtOutline,{FONT},{cap},&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,0,0,0,0,100,100,1,0,1,4,2,5,{int(W * 0.04)},{int(W * 0.04)},0,1
Style: TxtBox,{FONT},{cap},&H00FFFFFF,&H00FFFFFF,&H40000000,&H00000000,0,0,0,0,100,100,1,0,3,8,0,5,{int(W * 0.04)},{int(W * 0.04)},0,1
Style: TxtShadow,{FONT},{cap},&H00FFFFFF,&H00FFFFFF,&H00000000,&H50000000,0,0,0,0,100,100,1,0,1,0,6,5,{int(W * 0.04)},{int(W * 0.04)},0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


TEXT_STYLES = ("outline", "box", "shadow")
TEXT_ANIMS = ("none", "fade", "pop", "slide")


def ass_color(hex_color: str, default: str = "&HFFFFFF&") -> str:
    """#RRGGBB -> cor de override do ASS (&HBBGGRR&)."""
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(hex_color or ""))
    if not m:
        return default
    h = m.group(1).upper()
    return f"&H{h[4:6]}{h[2:4]}{h[0:2]}&"


def text_lines(text: str) -> list[str]:
    return [ln for ln in (clean_text(x) for x in str(text or "").replace("\r", "").split("\n")[:4]) if ln]


def text_size(t: dict, W: int, H: int) -> int:
    return max(8, int(round(min(W, H) * min(0.3, max(0.02, float(t.get("size", 0.08)))))))


def text_events(texts: list[dict], W: int, H: int, duration: float | None = None) -> list[str]:
    """Textos livres: posição (centro, 0–1), tamanho, cor, estilo e animação de entrada."""
    out = []
    for t in texts or []:
        lines = text_lines(t.get("text", ""))
        st, en = float(t.get("start", 0)), float(t.get("end", 0))
        if duration is not None:
            en = min(en, duration)
        if not lines or en - st < 0.05:
            continue
        fs = text_size(t, W, H)
        x = int(W * min(1.0, max(0.0, float(t.get("x", 0.5)))))
        y = int(H * min(1.0, max(0.0, float(t.get("y", 0.5)))))
        style = t.get("style") if t.get("style") in TEXT_STYLES else "outline"
        anim = t.get("anim") if t.get("anim") in TEXT_ANIMS else "pop"
        tags = [rf"\an5\fs{fs}\1c{ass_color(t.get('color', '#FFFFFF'))}"]
        if style == "outline":
            tags.append(rf"\bord{max(2, fs // 14)}\shad{max(1, fs // 30)}")
        elif style == "box":
            tags.append(rf"\bord{max(4, fs // 5)}\shad0\3c{ass_color(t.get('box_color', '#000000'), '&H000000&')}\3a&H40&")
        else:
            tags.append(rf"\bord0\shad{max(2, fs // 12)}\4a&H50&")
        dur_ms = int((en - st) * 1000)
        fade_out = min(180, dur_ms // 4)
        if anim == "slide":
            tags.append(rf"\move({x},{y + int(H * 0.05)},{x},{y},0,220)\fad(140,{fade_out})")
        else:
            tags.append(rf"\pos({x},{y})")
            if anim == "fade":
                tags.append(rf"\fad({min(220, dur_ms // 4)},{fade_out})")
            elif anim == "pop":
                tags.append(rf"\fad(0,{fade_out})\fscx70\fscy70\t(0,120,\fscx112\fscy112)\t(120,220,\fscx100\fscy100)")
        style_name = {"outline": "TxtOutline", "box": "TxtBox", "shadow": "TxtShadow"}[style]
        body = "\\N".join(lines)
        out.append(f"Dialogue: 4,{ts(st)},{ts(en)},{style_name},,0,0,0,,{{{''.join(tags)}}}{body}")
    return out


def chunk_words(words: list[dict], max_words: int = 3, max_chars: int = 16, max_gap: float = 0.6,
                upper: bool = True) -> list[dict]:
    """Agrupa palavras (com tempos de saída) em blocos curtos de legenda."""
    chunks: list[dict] = []
    cur: list[dict] = []
    for w in words:
        raw = clean_text(w["text"])
        eos = raw[-1:] in ".!?"
        txt = re.sub(r"[.,;:]+$", "", raw)   # legenda sem ponto/vírgula no fim
        txt = txt.upper() if upper else txt
        if not txt:
            continue
        w = {**w, "text": txt, "eos": eos}
        if cur:
            chars = sum(len(x["text"]) + 1 for x in cur) + len(txt)
            if len(cur) >= max_words or chars > max_chars or w["start"] - cur[-1]["end"] > max_gap \
                    or cur[-1].get("eos"):
                chunks.append({"start": cur[0]["start"], "end": cur[-1]["end"], "words": cur})
                cur = []
        cur.append(w)
    if cur:
        chunks.append({"start": cur[0]["start"], "end": cur[-1]["end"], "words": cur})
    for i, c in enumerate(chunks):  # segura o bloco na tela até o próximo começar (máx. +0,4 s)
        nxt = chunks[i + 1]["start"] if i + 1 < len(chunks) else c["end"] + 0.4
        c["end"] = max(c["end"], min(nxt, c["end"] + 0.4))
        c["text"] = " ".join(x["text"] for x in c["words"])
        c["words"] = [{"start": x["start"], "end": x["end"], "text": x["text"]} for x in c["words"]]
    return chunks


def callout_times(short: dict, kills: list[dict], own_only: bool) -> list[tuple[float, str]]:
    """Contador de abates no corte: 2K, 3K, 4K, ACE no instante de cada abate."""
    labels = {2: "2K", 3: "3K", 4: "4K", 5: "ACE"}
    times = []
    for clip, o0, _o1 in sequence(short.get("clips", [])):
        for k in kills:
            if own_only and not k.get("own"):
                continue
            r = src_to_out_in_clip(clip, k["t"])
            if r is not None:
                times.append(o0 + r)
    times.sort()
    out, n, last = [], 0, -99.0
    for t in times:
        if t - last < 0.5:
            continue
        n = n + 1 if t - last <= 30 else 1
        last = t
        if n >= 2:
            out.append((t, labels.get(n, "ACE")))
    return out


def build_ass(short: dict, W: int, H: int, kills: list[dict] | None = None,
              own_only: bool = False, duration: float | None = None) -> str:
    plat = PLATFORMS.get(short.get("platform", "tiktok"), PLATFORMS["tiktok"])
    lines = [_header(W, H, plat)]
    hook = clean_text(short.get("hook_text", "")).upper()
    secs = float(short.get("hook_seconds", 2.5) or 0)
    if hook and secs > 0:
        pop = r"{\fad(0,180)\fscx85\fscy85\t(0,140,\fscx106\fscy106)\t(140,260,\fscx100\fscy100)}"
        lines.append(f"Dialogue: 2,{ts(0)},{ts(secs)},Hook,,0,0,0,,{pop}{hook}")
    if short.get("captions_enabled", True):
        hl = r"{\c&H0000E5FF&}"
        normal = r"{\c&H00FFFFFF&}"
        vertical = H >= W   # vertical: caixa alta, palavra a palavra; 16:9: legenda comum
        for cap in short.get("captions") or []:
            words = cap.get("words") or []
            text = clean_text(cap.get("text", ""))
            text = text.upper() if vertical else text
            if not text:
                continue
            if vertical and words and len(words) > 1:
                # Palavra atual em amarelo (estilo "karaokê"), bloco inteiro visível.
                ws = [clean_text(w["text"]).upper() for w in words]
                for j, w in enumerate(words):
                    st = w["start"]
                    en = words[j + 1]["start"] if j + 1 < len(words) else cap["end"]
                    if en <= st:
                        continue
                    parts = [(hl + x + normal) if k == j else x for k, x in enumerate(ws)]
                    lines.append(f"Dialogue: 1,{ts(st)},{ts(en)},Caption,,0,0,0,,{' '.join(parts)}")
            else:
                lines.append(f"Dialogue: 1,{ts(cap['start'])},{ts(cap['end'])},Caption,,0,0,0,,{text}")
    if short.get("callouts") and kills:
        y = int(H * 0.60)   # abaixo da mira, acima das legendas
        for t, label in callout_times(short, kills, own_only):
            if duration is not None and t > duration:
                continue
            fx = rf"{{\pos({W // 2},{y})\fad(40,220)\fscx70\fscy70\t(0,120,\fscx115\fscy115)\t(120,240,\fscx100\fscy100)}}"
            lines.append(f"Dialogue: 3,{ts(t)},{ts(t + 1.1)},Callout,,0,0,0,,{fx}{label}")
    lines += text_events(short.get("texts") or [], W, H, duration)
    return "\n".join(lines) + "\n"


def to_srt(captions: list[dict]) -> str:
    def stamp(t: float) -> str:
        t = max(0.0, t)
        h, m = int(t // 3600), int((t % 3600) // 60)
        s = t - h * 3600 - m * 60
        return f"{h:02d}:{m:02d}:{int(s):02d},{int(round((s - int(s)) * 1000)) % 1000:03d}"
    out = []
    for i, c in enumerate(captions, 1):
        out.append(f"{i}\n{stamp(c['start'])} --> {stamp(c['end'])}\n{c['text']}\n")
    return "\n".join(out)


def thumb_ass(W: int, H: int, text: str) -> str:
    """Texto de thumbnail/capa: grande, amarelo com contorno grosso, levemente inclinado."""
    text = clean_text(text).upper()
    if H >= W:
        size, align, ml, mv = int(W * 0.20), 8, int(W * 0.06), int(H * 0.16)
    else:
        size, align, ml, mv = int(H * 0.30), 1, int(W * 0.045), int(H * 0.06)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Thumb,{FONT},{size},&H0000E5FF,&H0000E5FF,&H00000000,&H64000000,0,0,0,0,100,100,1,0,1,{max(6, size // 11)},{max(4, size // 18)},{align},{ml},{ml},{mv},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    return head + f"Dialogue: 0,{ts(0)},{ts(10)},Thumb,,0,0,0,,{{\\frz3}}{text}\n"
