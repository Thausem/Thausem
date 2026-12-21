"""Pacote de publicação: títulos, descrição com capítulos, hashtags, thumbnails e capas.

Regras seguidas:
- Capítulos do YouTube: o primeiro em 00:00, pelo menos 3, em ordem, cada um
  com 10 s ou mais (senão o YouTube ignora os capítulos).
- Título: até 100 caracteres; o que importa fica nos primeiros ~60 (o resto
  é cortado na busca e no celular).
- Hashtags: as 3 primeiras da descrição aparecem acima do título; mais de 15
  faz o YouTube ignorar todas. Nos cortes, 3 a 5 hashtags relevantes.
- Thumbnail: 1280x720 (16:9), JPG abaixo de 2 MB, texto curto e grande.
"""

from __future__ import annotations

import math
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np

from . import media, overlay
from .profiles import PLATFORMS, get_profile
from .retime import sequence, timeline_length

CHAPTER_MIN = 10.0


_KEEP_UPPER = re.compile(r"^(\d+K|ACE|CS2?|LOL|MVP|AWP|1V\d|\d+V\d|HS|KDA)[!?.,]*$", re.I)


def nice_case(text: str) -> str:
    """'3K LIMPO NO CLUTCH' -> '3K limpo no clutch' (mantém siglas do jogo)."""
    words = (text or "").strip().split()
    out = []
    for i, w in enumerate(words):
        if _KEEP_UPPER.match(w):
            out.append(w.upper())
        else:
            lw = w.lower()
            out.append(lw[:1].upper() + lw[1:] if i == 0 else lw)
    return " ".join(out)


def duration_words(seconds: float) -> str:
    if seconds < 90:
        return f"{int(round(seconds))} segundos"
    m = int(round(seconds / 60))
    return f"{m} minuto" + ("s" if m != 1 else "")


def fmt_ts(t: float) -> str:
    t = int(max(0, math.floor(t + 1e-6)))
    h, m, s = t // 3600, (t % 3600) // 60, t % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _blocks(clips: list[dict]) -> list[dict]:
    """Agrupa os clipes por sequência (round/luta): início na saída, rótulo, abates."""
    blocks: list[dict] = []
    for c, o0, o1 in sequence(clips):
        g = c.get("group") or c.get("id")
        if blocks and blocks[-1]["group"] == g:
            blocks[-1]["end"] = o1
            continue
        blocks.append({"group": g, "start": o0, "end": o1, "label": c.get("label") or "",
                       "kind": c.get("kind", "highlight"), "kills": int(c.get("kills", 0) or 0),
                       "score": float(c.get("score", 0) or 0)})
    return blocks


def chapters(project: dict) -> dict:
    clips = [c for c in project.get("timeline", []) if c.get("enabled", True)]
    blocks = _blocks(clips)
    if not blocks:
        return {"ok": False, "items": [], "reason": "A linha do tempo está vazia."}
    # Junta blocos curtos ao anterior até todos terem >= 10 s.
    merged: list[dict] = []
    for b in blocks:
        if merged and (merged[-1]["end"] - merged[-1]["start"] < CHAPTER_MIN or b["end"] - b["start"] < CHAPTER_MIN):
            m = merged[-1]
            m["end"] = b["end"]
            if b["score"] > m["score"]:
                m["label"], m["kills"], m["score"] = b["label"], b["kills"], b["score"]
            continue
        merged.append(dict(b))
    if len(merged) > 1 and merged[-1]["end"] - merged[-1]["start"] < CHAPTER_MIN:
        last = merged.pop()
        merged[-1]["end"] = last["end"]
    items = []
    n = 0
    for i, b in enumerate(merged):
        if i == 0 and b["kind"] == "teaser":
            title = "Abertura"
        else:
            n += 1
            lab = (b["label"] or "Destaque").replace("Marcado: ", "")
            title = f"{n:02d} · {lab}"
        items.append({"t": round(0.0 if i == 0 else b["start"], 2), "title": title})
    ok = len(items) >= 3
    return {"ok": ok, "items": items,
            "reason": "" if ok else "O YouTube precisa de pelo menos 3 capítulos de 10 s ou mais."}


def _kill_count(project: dict, clips: list[dict]) -> int:
    groups = {}
    for c in clips:
        if c.get("enabled", True) and c.get("kind") != "teaser":
            groups[c.get("group")] = max(groups.get(c.get("group"), 0), int(c.get("kills", 0) or 0))
    return sum(groups.values())


def best_label(clips: list[dict]) -> str:
    best = max((c for c in clips if c.get("enabled", True)), key=lambda c: c.get("score", 0), default=None)
    return (best or {}).get("label", "").replace("Marcado: ", "") or "Melhores momentos"


def youtube_meta(project: dict) -> dict:
    mode = project.get("mode", "free")
    profile = get_profile(mode)
    clips = project.get("timeline", [])
    label = best_label(clips)
    dur = timeline_length(clips)
    kills = _kill_count(project, clips)
    titles = [t.format(label=label) for t in profile.titles]
    if kills >= 3 and mode in ("cs2", "lol"):
        titles.insert(0, f"{kills} abates em {duration_words(dur)} — "
                         f"{'CS2' if mode == 'cs2' else 'League of Legends'}")
    titles = [t[:100] for t in dict.fromkeys(titles)]
    ch = chapters(project)
    tags = [h.lstrip("#") for h in profile.hashtags]
    hashtags = profile.hashtags[:3]
    hook = {
        "cs2": f"{label} e os melhores rounds da partida. Qual foi o melhor lance?",
        "lol": f"{label} e as melhores jogadas da partida. Qual foi a melhor luta?",
    }.get(mode, "Os melhores momentos dessa gameplay. Qual foi o melhor?")
    lines = [hook, ""]
    if ch["ok"]:
        lines.append("Capítulos:")
        lines += [f"{fmt_ts(c['t'])} {c['title']}" for c in ch["items"]]
        lines.append("")
    lines.append(" ".join(hashtags))
    return {"titles": titles, "description": "\n".join(lines), "tags": tags, "hashtags": hashtags,
            "chapters": ch}


def short_meta(project: dict, short: dict) -> dict:
    profile = get_profile(project.get("mode", "free"))
    plat = short.get("platform", "tiktok")
    hook = (short.get("hook_text") or short.get("label") or "").strip()
    hashtags = list(profile.hashtags[:4])
    if plat == "shorts":
        hashtags = ["#shorts"] + hashtags[:3]
    question = {"cs2": "Você faria esse round?", "lol": "Você faria essa jogada?"}.get(
        project.get("mode", "free"), "O que você achou?")
    caption = f"{nice_case(hook)} — {question}" if hook else question
    title = f"{nice_case(hook) or 'Melhor momento'} {' '.join(hashtags[:2])}".strip()[:100]
    return {"platform": plat, "platform_label": PLATFORMS.get(plat, {}).get("label", plat),
            "caption": f"{caption}\n\n{' '.join(hashtags)}", "title": title, "hashtags": hashtags}


# ---------------------------------------------------------------------------
# Thumbnails
# ---------------------------------------------------------------------------

def thumbnail_candidates(project: dict, analysis, count: int = 6) -> list[float]:
    """Instantes (na origem) bons para thumbnail: perto dos melhores lances,
    imagem nítida e colorida, sem tela cinza/morta."""
    a = analysis
    clips = [c for c in project.get("timeline", []) if c.get("enabled", True) and c.get("kind") != "teaser"]
    if a is None or a.n == 0 or not clips:
        return []
    sharp = a.sharp / (np.percentile(a.sharp, 95) + 1e-9)
    sat = a.sat / (np.percentile(a.sat, 95) + 1e-9)
    luma_ok = ((a.luma > 0.12) & (a.luma < 0.85)).astype(float)
    quality = np.clip(sharp, 0, 1.5) * np.clip(sat, 0.2, 1.5) * luma_ok
    groups: dict[str, list[dict]] = {}
    for c in clips:
        if c.get("media"):          # mídia importada: não é um quadro da gravação
            continue
        groups.setdefault(c.get("group") or c["id"], []).append(c)
    ranked = sorted(groups.values(), key=lambda cs: -max(c.get("score", 0) for c in cs))
    out: list[float] = []
    for cs in ranked:
        s, e = min(c["start"] for c in cs), max(c["end"] for c in cs)
        fx = [c["fx_t"] for c in cs if c.get("fx_t") is not None]
        center = fx[0] if fx else (s + e) / 2
        lo, hi = max(s, center - 2.0), min(e, center + 1.0)
        i0, i1 = a.idx(lo), max(a.idx(lo) + 1, a.idx(hi))
        seg = quality[i0:i1]
        if seg.size == 0:
            continue
        t = (i0 + int(np.argmax(seg))) * a.hop
        if all(abs(t - x) > 3 for x in out):
            out.append(round(float(t), 2))
        if len(out) >= count:
            break
    return out


def thumb_text(project: dict, t: float) -> str:
    clips = [c for c in project.get("timeline", []) if c.get("enabled", True)]
    near = [c for c in clips if c["start"] - 2 <= t <= c["end"] + 2 and not c.get("media")]
    label = (max(near, key=lambda c: c.get("score", 0)).get("label") if near else "") or ""
    label = label.replace("Marcado: ", "")
    mode = project.get("mode")
    if mode == "cs2" and label in ("ACE", "4K", "3K"):
        return label + "!"
    if mode == "lol" and label.startswith("Teamfight"):
        return "TEAMFIGHT INSANA"
    return {"cs2": "QUE ROUND", "lol": "QUE JOGADA"}.get(mode, "OLHA ISSO")


def render_thumbnail(project: dict, source: str | Path, t: float, text: str, out: str | Path,
                     workdir: str | Path, vertical: bool = False, lut_path: str | Path | None = None) -> Path:
    """Thumbnail 1280x720 (ou capa 1080x1920) com a cor do projeto, contraste extra e texto grande."""
    from . import render
    workdir = Path(workdir).resolve()
    render._prepare_workdir(workdir)
    info = project["source"]
    W, H = (1080, 1920) if vertical else (1280, 720)
    g = render.Graph()
    v = g.one("0:v", ["trim=end_frame=1", *render.input_color_filters(info)], "in")
    masks = [m for m in project.get("masks") or [] if m.get("enabled", True) and m.get("w") and m.get("h")]
    v = render.mask_graph(g, v, masks, info["width"], info["height"], t, t + 0.001)      # nick ou chat escondido
    if vertical:
        geo = {"layout": "crop", "cx": 0.5, "cz": 1.0}
        lay = render.layout_vertical(g, v, W, H, {"layout": "crop"}, info["width"], info["height"], geo)
    else:
        lay = render.layout_main(g, v, W, H, "fill")
    lut_file = None
    if lut_path and Path(lut_path).exists() and (project.get("color") or {}).get("lut"):
        shutil.copy2(lut_path, workdir / "look.cube")
        lut_file = "look.cube"
    col = render.color_graph(g, lay, project.get("color", {}), lut_file,
                             float((project.get("color") or {}).get("lut_mix", 1.0)))
    (workdir / "thumb.ass").write_text(overlay.thumb_ass(W, H, text), encoding="utf-8")
    fin = g.one(col, ["eq=contrast=1.06:saturation=1.2", "vignette=angle=PI/5",
                      "ass=filename=thumb.ass:fontsdir=fonts"], "thumb")
    (workdir / "thumb.txt").write_text(g.text(), encoding="utf-8")
    out = Path(out).resolve()
    cmd = [media.ffmpeg_bin(), "-y", "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", str(source),
           "-filter_complex_script", "thumb.txt", "-map", f"[{fin}]", "-frames:v", "1", "-q:v", "2", str(out)]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=workdir, encoding="utf-8", errors="ignore")
    shutil.rmtree(workdir, ignore_errors=True)
    if proc.returncode != 0 or not out.exists():
        raise media.MediaError(proc.stderr[-600:])
    return out
