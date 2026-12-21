"""Perfis de edição (modos) e regras de cada plataforma.

Cada modo descreve:
  * quais sinais da análise indicam um "momento bom" (pesos);
  * regiões da tela (HUD) que mudam quando algo importante acontece
    (kill feed do CS2, anúncios de abate do LoL...);
  * ritmo dos cortes (quanto contexto antes/depois de cada pico);
  * correção de cor e tratamento de áudio padrão;
  * efeitos típicos do gênero (zoom de impacto, câmera lenta).

Os números aqui são pontos de partida calibrados para gameplay gravado em
16:9 com HUD padrão. Tudo o que for gerado a partir deles pode ser ajustado
manualmente na interface.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field, asdict


# ---------------------------------------------------------------------------
# Plataformas
# ---------------------------------------------------------------------------

PLATFORMS: dict[str, dict] = {
    "youtube": {
        "label": "YouTube (vídeo longo)",
        "aspect": "16:9",
        "width": 1920,
        "height": 1080,
        "loudness": -14.0,
    },
    "tiktok": {
        "label": "TikTok",
        "aspect": "9:16",
        "width": 1080,
        "height": 1920,
        # Faixa de duração que o modo automático busca (segundos).
        "min_duration": 15.0,
        "max_duration": 34.0,
        "ideal_duration": 24.0,
        "loudness": -14.0,
        # Área "segura": a UI do app cobre ~ topo 8% e base 20% e a lateral direita.
        "safe_top": 0.10,
        "safe_bottom": 0.22,
    },
    "reels": {
        "label": "Instagram Reels",
        "aspect": "9:16",
        "width": 1080,
        "height": 1920,
        "min_duration": 12.0,
        "max_duration": 30.0,
        "ideal_duration": 20.0,
        "loudness": -14.0,
        "safe_top": 0.12,
        "safe_bottom": 0.25,
    },
    "shorts": {
        "label": "YouTube Shorts",
        "aspect": "9:16",
        "width": 1080,
        "height": 1920,
        "min_duration": 20.0,
        "max_duration": 58.0,
        "ideal_duration": 40.0,
        "loudness": -14.0,
        "safe_top": 0.10,
        "safe_bottom": 0.20,
    },
}

SHORT_PLATFORMS = ("tiktok", "reels", "shorts")


# ---------------------------------------------------------------------------
# Modos
# ---------------------------------------------------------------------------

@dataclass
class Region:
    """Retângulo em coordenadas normalizadas (0..1) da tela do jogo."""

    name: str
    x: float
    y: float
    w: float
    h: float
    weight: float = 1.0


@dataclass
class Profile:
    key: str
    label: str
    description: str
    # Pesos dos sinais (todos normalizados 0..1 na análise).
    weights: dict[str, float]
    regions: list[Region] = field(default_factory=list)
    # Peso negativo para tela dessaturada (ex.: tela cinza da morte no LoL).
    death_penalty: float = 0.0
    # Ritmo
    pre_roll: float = 4.0          # segundos antes do pico
    post_roll: float = 2.0         # segundos depois do pico
    min_clip: float = 3.0
    max_clip: float = 25.0
    merge_gap: float = 2.5         # picos mais próximos que isso viram um clipe só
    min_peak_gap: float = 1.5
    peak_percentile: float = 80.0  # limiar de pico (percentil do score)
    smooth_seconds: float = 1.0
    teaser_seconds: float = 4.0    # "cold open" no início do vídeo longo
    # Efeitos automáticos nos picos mais fortes
    punch_zoom: float = 1.0        # 1.0 = desligado
    slowmo_speed: float = 1.0      # 1.0 = desligado
    slowmo_seconds: float = 0.0
    effects_top_fraction: float = 0.25  # fração dos melhores picos que recebe efeitos
    # Cor (aplicada sobre a correção automática)
    color: dict[str, float] = field(default_factory=dict)
    # Áudio
    audio: dict[str, float] = field(default_factory=dict)
    # Layout padrão dos cortes verticais: "crop" (corta no centro) ou "blur"
    vertical_layout: str = "crop"
    vertical_crop_zoom: float = 1.0
    hook_texts: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


NEUTRAL_COLOR = {
    "brightness": 0.0,   # -1..1 (eq)
    "contrast": 1.0,     # 0..2
    "saturation": 1.0,   # 0..3
    "gamma": 1.0,        # 0.1..10
    "vibrance": 0.0,     # -2..2
    "warmth": 0.0,       # -1..1 (colorbalance: + quente / - frio)
    "sharpen": 0.0,      # 0..2 (unsharp)
}

NEUTRAL_AUDIO = {
    "game_volume": 1.0,
    "loudness": -14.0,      # LUFS integrado alvo
    "compressor": 1.0,      # 0 desliga, 1 = padrão
    "highpass": 40.0,       # Hz, 0 desliga
    "music_volume": 0.25,
    "ducking": 1.0,         # abaixa a música quando o jogo fica alto
    "fade": 0.6,            # fade in/out no começo e fim (s)
}


PROFILES: dict[str, Profile] = {
    "free": Profile(
        key="free",
        label="Modo livre",
        description=(
            "Para qualquer vídeo. Usa volume, transientes de áudio, movimento e "
            "trocas de cena para achar os trechos mais intensos. Cor apenas "
            "corrigida (sem look), sem efeitos automáticos."
        ),
        weights={"loudness": 0.35, "transient": 0.25, "motion": 0.25, "scene": 0.15},
        pre_roll=3.0,
        post_roll=3.0,
        min_clip=3.0,
        max_clip=30.0,
        merge_gap=3.0,
        peak_percentile=75.0,
        color={**NEUTRAL_COLOR},
        audio={**NEUTRAL_AUDIO},
        vertical_layout="blur",
        hook_texts=["ESPERA O FINAL 👀", "OLHA ISSO"],
    ),
    "lol": Profile(
        key="lol",
        label="League of Legends",
        description=(
            "Prioriza lutas em equipe e abates: picos de áudio (habilidades, "
            "anúncio de abate), mudanças no banner central de anúncios e no "
            "kill feed. Penaliza tela cinza (morte). Clipes com mais contexto "
            "antes da luta, cor mais saturada (o jogo é muito colorido)."
        ),
        weights={"loudness": 0.25, "transient": 0.20, "motion": 0.20, "scene": 0.0, "hud": 0.35},
        regions=[
            # Banner de anúncios ("Double Kill", "Ace", dragão...) — centro/topo.
            Region("anuncio", 0.30, 0.14, 0.40, 0.16, 1.0),
            # Kill feed — lateral direita.
            Region("killfeed", 0.80, 0.18, 0.20, 0.30, 0.8),
            # Placar de abates (canto superior direito).
            Region("placar", 0.82, 0.0, 0.18, 0.05, 0.6),
        ],
        death_penalty=0.6,
        pre_roll=6.0,
        post_roll=3.0,
        min_clip=4.0,
        max_clip=35.0,
        merge_gap=5.0,
        min_peak_gap=2.0,
        peak_percentile=78.0,
        smooth_seconds=1.5,
        teaser_seconds=5.0,
        punch_zoom=1.0,
        slowmo_speed=0.6,
        slowmo_seconds=1.2,
        effects_top_fraction=0.15,
        color={**NEUTRAL_COLOR, "contrast": 1.08, "saturation": 1.18, "vibrance": 0.25,
               "warmth": 0.04, "sharpen": 0.35},
        audio={**NEUTRAL_AUDIO, "compressor": 1.0},
        vertical_layout="crop",
        vertical_crop_zoom=1.0,
        hook_texts=["PENTAKILL? 😳", "ESSE OUTPLAY 🔥", "1v5 IMPOSSÍVEL"],
    ),
    "cs2": Profile(
        key="cs2",
        label="Counter-Strike 2",
        description=(
            "Prioriza abates: novas entradas no kill feed (canto superior "
            "direito), transientes fortes (tiros/headshots) e flicks rápidos. "
            "Clipes curtos e secos, ritmo acelerado, zoom de impacto e câmera "
            "lenta nos melhores abates, contraste e nitidez altos."
        ),
        weights={"loudness": 0.15, "transient": 0.30, "motion": 0.15, "scene": 0.0, "hud": 0.40},
        regions=[
            # Kill feed — canto superior direito.
            Region("killfeed", 0.72, 0.05, 0.28, 0.22, 1.0),
            # Mira/centro: flicks geram muita variação aqui.
            Region("mira", 0.42, 0.40, 0.16, 0.20, 0.35),
        ],
        death_penalty=0.0,
        pre_roll=3.0,
        post_roll=1.5,
        min_clip=2.5,
        max_clip=20.0,
        merge_gap=3.0,
        min_peak_gap=0.8,
        peak_percentile=82.0,
        smooth_seconds=0.5,
        teaser_seconds=3.0,
        punch_zoom=1.18,
        slowmo_speed=0.5,
        slowmo_seconds=0.8,
        effects_top_fraction=0.25,
        color={**NEUTRAL_COLOR, "contrast": 1.12, "saturation": 1.10, "vibrance": 0.15,
               "warmth": -0.03, "sharpen": 0.6},
        audio={**NEUTRAL_AUDIO, "compressor": 1.2},
        vertical_layout="crop",
        vertical_crop_zoom=1.0,
        hook_texts=["ACE NO CLUTCH 🔥", "1 TAP 💀", "ESSE FLICK..."],
    ),
}


def get_profile(key: str) -> Profile:
    if key not in PROFILES:
        raise KeyError(f"Modo desconhecido: {key!r}. Use um de {list(PROFILES)}")
    return copy.deepcopy(PROFILES[key])


def public_profiles() -> list[dict]:
    """Resumo dos modos para a interface."""
    return [
        {"key": p.key, "label": p.label, "description": p.description}
        for p in PROFILES.values()
    ]
