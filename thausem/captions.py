"""Legendas automáticas (fala -> texto, palavra a palavra) com faster-whisper.

É opcional: sem o pacote instalado o editor funciona igual, só sem este botão.
Só transcreve os trechos que entram nos vídeos (bem mais rápido que a partida
inteira) e guarda o resultado; ao reeditar, só o que faltar é transcrito.
Filtra as "alucinações" típicas do Whisper em trechos só com som de jogo.
"""

from __future__ import annotations

import re
import threading
from pathlib import Path
from typing import Callable

from . import media, overlay
from .retime import sequence, src_to_out_in_clip

_MODELS: dict[tuple[str, str], object] = {}
_LOCK = threading.Lock()

# Frases que o Whisper inventa em silêncio/ruído (pt e en).
HALLUCINATIONS = (
    "obrigado por assistir", "obrigada por assistir", "legendas pela comunidade", "amara.org",
    "inscreva-se", "se inscreva", "legenda adriana", "legendado por", "tradução e legendas",
    "thanks for watching", "thank you for watching", "subtitles by", "please subscribe",
    "legendas por", "legenda por", "transcrição por", "obrigado pela atenção", "até o próximo vídeo",
    "www.", ".com.br", "[música]", "(música)", "♪",
)

# Contexto para o Whisper: vocabulário de cada jogo, com a grafia e a pontuação
# que queremos na legenda. Melhora bastante nomes de armas, objetivos e gírias.
PROMPTS = {
    "pt": {
        "cs2": ("Partida de Counter-Strike 2 em português. Ace, clutch, headshot, AWP, AK, M4, Deagle, "
                "bomba plantada, defusa, rush no B, mid, smoke, flash, molotov, eco, full buy, rifle, "
                "um contra três, last, boa, que tiro!"),
        "lol": ("Partida de League of Legends em português. Barão, dragão, Arauto, torre, inibidor, Nexus, "
                "gank, jungle, mid, top, bot, suporte, ADC, ultimate, flash, ignite, double kill, triple kill, "
                "quadra kill, pentakill, teamfight, farm, ward, outplay. Que jogada!"),
        "free": "Gameplay comentado em português do Brasil. Que jogada! Boa, vamos lá.",
    },
    "en": {
        "cs2": "Counter-Strike 2 match. Ace, clutch, headshot, AWP, AK, M4, Deagle, bomb planted, defuse, eco.",
        "lol": "League of Legends match. Baron, dragon, Herald, tower, inhibitor, gank, jungle, pentakill.",
        "free": "Gameplay commentary. Let's go!",
    },
    "es": {
        "cs2": "Partida de Counter-Strike 2. Ace, clutch, headshot, AWP, AK, bomba, defusar, eco.",
        "lol": "Partida de League of Legends. Barón, dragón, Heraldo, torre, inhibidor, gank, pentakill.",
        "free": "Gameplay comentado en español. ¡Qué jugada!",
    },
}


def prompt_for(mode: str | None, language: str | None) -> str | None:
    by_lang = PROMPTS.get((language or "").lower()[:2])
    if not by_lang:
        return None
    return by_lang.get(mode or "free") or by_lang.get("free")


def available() -> bool:
    try:
        import faster_whisper  # noqa: F401
        return True
    except Exception:
        return False


def _device(pref: str) -> str:
    if pref in ("cpu", "cuda"):
        return pref
    try:
        import ctranslate2
        return "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
    except Exception:
        return "cpu"


def load_model(name: str, device: str, cache_dir: str | Path):
    from faster_whisper import WhisperModel
    dev = _device(device)
    key = (name, dev)
    with _LOCK:
        if key not in _MODELS:
            _MODELS[key] = WhisperModel(name, device=dev, compute_type="float16" if dev == "cuda" else "int8",
                                        download_root=str(Path(cache_dir)))
        return _MODELS[key]


def merge_ranges(ranges: list[tuple[float, float]], pad: float = 0.4, gap: float = 1.5,
                 duration: float | None = None) -> list[tuple[float, float]]:
    rs = sorted((max(0.0, s - pad), e + pad if duration is None else min(duration, e + pad)) for s, e in ranges if e > s)
    out: list[list[float]] = []
    for s, e in rs:
        if out and s - out[-1][1] <= gap:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return [(s, e) for s, e in out]


def subtract(ranges: list[tuple[float, float]], covered: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Partes de `ranges` que ainda não foram transcritas."""
    out = []
    for s, e in ranges:
        cur = [(s, e)]
        for cs, ce in covered:
            nxt = []
            for a, b in cur:
                if ce <= a or cs >= b:
                    nxt.append((a, b))
                    continue
                if cs > a:
                    nxt.append((a, cs))
                if ce < b:
                    nxt.append((ce, b))
            cur = nxt
        out += [(a, b) for a, b in cur if b - a >= 0.5]
    return out


def transcribe(path: str | Path, track: int, ranges: list[tuple[float, float]], *, model: str = "base",
               device: str = "auto", language: str | None = "pt", cache_dir: str | Path,
               initial_prompt: str | None = None,
               progress: Callable[[float], None] | None = None,
               cancel: threading.Event | None = None) -> list[dict]:
    """Palavras com tempo na origem: [{start, end, text, p}]."""
    m = load_model(model, device, cache_dir)
    prompt_l = (initial_prompt or "").lower()
    total = sum(e - s for s, e in ranges) or 1.0
    done = 0.0
    words: list[dict] = []
    for s, e in ranges:
        if cancel is not None and cancel.is_set():
            break
        audio = media.read_audio(path, 16000, track, 1, s, e - s)
        if audio.size < 1600:
            done += e - s
            continue
        segments, _info = m.transcribe(audio, language=language or None, word_timestamps=True,
                                       initial_prompt=initial_prompt or None,
                                       vad_filter=True, condition_on_previous_text=False,
                                       beam_size=5, no_speech_threshold=0.6)
        for seg in segments:
            text = (seg.text or "").strip().lower()
            if not text or any(h in text for h in HALLUCINATIONS):
                continue
            if prompt_l and len(text) > 18 and text.strip(" .!?") in prompt_l:
                continue          # o Whisper repetindo o contexto num trecho sem fala
            if seg.no_speech_prob > 0.6 and seg.avg_logprob < -0.8:
                continue
            for w in seg.words or []:
                t = (w.word or "").strip()
                if not t:
                    continue
                words.append({"start": round(s + w.start, 3), "end": round(s + w.end, 3), "text": t,
                              "p": round(float(w.probability), 2)})
        done += e - s
        if progress:
            progress(min(1.0, done / total))
    words.sort(key=lambda w: w["start"])
    return words


def merge_words(old: list[dict], new: list[dict]) -> list[dict]:
    out = sorted(old + new, key=lambda w: w["start"])
    dedup: list[dict] = []
    for w in out:
        if dedup and abs(dedup[-1]["start"] - w["start"]) < 0.05 and dedup[-1]["text"] == w["text"]:
            continue
        dedup.append(w)
    return dedup


def words_for_clips(words: list[dict], clips: list[dict], min_prob: float = 0.25) -> list[dict]:
    """Converte as palavras para o tempo de saída de uma linha do tempo (some o que foi cortado)."""
    out = []
    for c, o0, _o1 in sequence(clips):
        for w in words:
            if w.get("p", 1.0) < min_prob:
                continue
            mid = (w["start"] + w["end"]) / 2
            if not (c["start"] <= mid < c["end"]):
                continue
            a = src_to_out_in_clip(c, max(c["start"], w["start"]))
            b = src_to_out_in_clip(c, min(c["end"], w["end"]))
            if a is None or b is None:
                continue
            out.append({"start": round(o0 + a, 3), "end": round(o0 + max(b, a + 0.08), 3), "text": w["text"]})
    out.sort(key=lambda w: w["start"])
    return out


def build_captions(words: list[dict], clips: list[dict], vertical: bool = True) -> list[dict]:
    ws = words_for_clips(words, clips)
    if vertical:
        return overlay.chunk_words(ws, max_words=3, max_chars=16)
    return overlay.chunk_words(ws, max_words=7, max_chars=42, max_gap=0.8, upper=False)


def clip_ranges(clips: list[dict]) -> list[tuple[float, float]]:
    return [(float(c["start"]), float(c["end"])) for c in clips if c.get("enabled", True) and not c.get("media")]


def pick_track(project: dict) -> int:
    tracks = (project.get("audio") or {}).get("tracks") or []
    for role in ("voice", "game"):
        for t in tracks:
            if t.get("role") == role:
                return int(t["index"])
    return 0


def strip_punct(text: str) -> str:
    return re.sub(r"[.,;:]+$", "", text)
