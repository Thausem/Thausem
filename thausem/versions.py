"""Versões do projeto: um retrato da edição que dá para guardar e recuperar.

O Ctrl+Z some quando a página fecha; a versão fica salva com o projeto. O editor
também guarda uma sozinho antes de refazer a pré-edição ou voltar a outra versão.
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

from .retime import timeline_length

# O que é edição (a gravação, a biblioteca, a música, a LUT e o arquivo do logo não entram).
KEYS = ("timeline", "shorts", "color", "audio", "export", "markers", "texts", "sfx_marks", "overlays", "masks", "joins",
        "subtitles", "subtitles_edited", "subtitles_sig", "captions_auto", "mode", "mode_label", "format", "format_label",
        "target_duration", "options", "color_auto", "color_look", "curve", "kills", "events", "dead", "warnings",
        "brief_result")
MAX_MANUAL = 30
MAX_AUTO = 10


def _dir(d: Path) -> Path:
    return d / "versions"


def save(d: Path, p: dict, name: str, auto: bool = False) -> dict | None:
    if p.get("status") != "ready":
        return None
    vdir = _dir(d)
    vdir.mkdir(exist_ok=True)
    meta = {"id": uuid.uuid4().hex[:12], "name": name, "at": time.time(), "auto": auto,
            "length": round(timeline_length(p.get("timeline") or []), 2), "shorts": len(p.get("shorts") or []),
            "clips": sum(1 for c in p.get("timeline") or [] if c.get("enabled", True))}
    tmp = vdir / f"{meta['id']}.tmp"
    tmp.write_text(json.dumps({"meta": meta, "data": {k: p[k] for k in KEYS if k in p}}, ensure_ascii=False),
                   encoding="utf-8")
    tmp.replace(vdir / f"{meta['id']}.json")
    kept = {True: 0, False: 0}
    for m in listing(d):
        kept[m["auto"]] += 1
        if kept[m["auto"]] > (MAX_AUTO if m["auto"] else MAX_MANUAL):
            delete(d, m["id"])
    return meta


def listing(d: Path) -> list[dict]:
    out = []
    for f in _dir(d).glob("*.json"):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8"))["meta"])
        except (OSError, ValueError, KeyError):
            continue
    return sorted(out, key=lambda m: -m["at"])


def read(d: Path, vid: str) -> dict | None:
    f = _dir(d) / f"{vid}.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))["data"]
    except (OSError, ValueError, KeyError):
        return None


def apply(p: dict, data: dict) -> None:
    for k in KEYS:
        if k in data:
            p[k] = data[k]
        elif k in ("overlays", "masks", "texts", "sfx_marks", "subtitles", "markers"):
            p[k] = []
        elif k in ("joins", "subtitles_edited", "subtitles_sig", "brief_result"):
            p.pop(k, None)


def delete(d: Path, vid: str) -> None:
    (_dir(d) / f"{vid}.json").unlink(missing_ok=True)
