"""Modos de edição (Livre, LoL, CS2), formatos de vídeo e regras de plataforma.

Tudo aqui é ponto de partida: o editor deixa ajustar qualquer valor gerado.
As justificativas (pesquisa de 2026) estão em docs/ANALISE.md.
"""

from __future__ import annotations

import copy
from dataclasses import asdict, dataclass, field

# ---------------------------------------------------------------------------
# Plataformas (specs técnicas de saída)
# ---------------------------------------------------------------------------

PLATFORMS: dict[str, dict] = {
    "youtube": {
        "label": "YouTube (vídeo longo)", "aspect": "16:9", "vertical": False,
        "loudness": -14.0, "audio_kbps": 384,
    },
    "tiktok": {
        "label": "TikTok", "aspect": "9:16", "vertical": True, "width": 1080, "height": 1920,
        # Interface do app cobre o topo e a base (legenda/descrição/botões).
        "safe_top": 0.10, "safe_bottom": 0.22, "safe_right": 0.12,
        "loudness": -14.0, "audio_kbps": 256,
    },
    "tiktok60": {
        "label": "TikTok 1 min+ (Recompensas)", "aspect": "9:16", "vertical": True,
        "width": 1080, "height": 1920, "safe_top": 0.10, "safe_bottom": 0.22, "safe_right": 0.12,
        "loudness": -14.0, "audio_kbps": 256,
    },
    "reels": {
        "label": "Instagram Reels", "aspect": "9:16", "vertical": True, "width": 1080, "height": 1920,
        "safe_top": 0.12, "safe_bottom": 0.25, "safe_right": 0.12,
        "loudness": -14.0, "audio_kbps": 256,
    },
    "shorts": {
        "label": "YouTube Shorts", "aspect": "9:16", "vertical": True, "width": 1080, "height": 1920,
        "safe_top": 0.10, "safe_bottom": 0.20, "safe_right": 0.12,
        "loudness": -14.0, "audio_kbps": 256,
    },
}

SHORT_PLATFORMS = ("tiktok", "reels", "shorts")

# Recomendações do YouTube (Mbps) para upload SDR: (altura, alta taxa de quadros)
YOUTUBE_BITRATE = {
    (720, False): 5, (720, True): 7.5,
    (1080, False): 8, (1080, True): 12,
    (1440, False): 16, (1440, True): 24,
    (2160, False): 40, (2160, True): 60,
}


# ---------------------------------------------------------------------------
# Estruturas
# ---------------------------------------------------------------------------

@dataclass
class Region:
    """Área do HUD em unidades de uma tela 16:9 de referência (0..1).

    `anchor` diz a que borda a área está presa: em telas mais largas (21:9)
    o HUD acompanha a borda, então a posição é recalculada pela âncora.
    """

    name: str
    x: float
    y: float
    w: float
    h: float
    weight: float = 1.0
    anchor: str = "center"      # left | right | center
    role: str = "hud"           # killfeed | banner | score | center | hud


@dataclass
class Format:
    key: str
    label: str
    description: str
    min_s: float
    max_s: float
    ideal_s: float
    order: str = "chrono"       # chrono (cronológico) | crescendo (melhor por último)
    teaser: bool = True         # abertura com o melhor lance ("cold open")
    context: float = 1.0        # multiplica o pré/pós-roll (mais contexto = 2.0)
    max_clip: float | None = None


@dataclass
class Profile:
    key: str
    label: str
    short_label: str
    description: str
    weights: dict[str, float]
    regions: list[Region] = field(default_factory=list)
    own_kill_red: bool = False      # CS2: seus abates aparecem com borda vermelha no feed
    death_grey: float = 0.0         # LoL: penaliza tela cinza (morte)
    pre_roll: float = 4.0
    post_roll: float = 2.0
    min_clip: float = 3.0
    max_clip: float = 25.0
    merge_gap: float = 2.5
    min_peak_gap: float = 1.5
    peak_percentile: float = 80.0
    smooth_seconds: float = 1.0
    teaser_seconds: float = 4.0
    # Sequências de abates
    chain_gap: float = 15.0         # abates com intervalo menor viram uma sequência (round/luta)
    round_kills: int = 0            # máx. de abates seus numa sequência (CS2: 5 = ACE); 0 = sem limite
    chain_break: float = 6.0        # tempo parado (ou morto) entre abates que separa as sequências
    continuous_gap: float = 2.5     # intervalo até o qual o clipe segue sem cortes
    jump_cut_gap: float = 7.0       # acima disso, corte seco entre os abates
    gap_speed: float = 1.5          # acelera o trecho entre abates (continuous..jump_cut)
    # Efeitos
    punch_zoom: float = 1.0
    zoom_ease: float = 0.12
    slowmo_speed: float = 1.0
    slowmo_seconds: float = 0.0
    ramp: float = 0.2
    effects_top_fraction: float = 0.25
    # Shorts
    hook_pre: float = 1.2           # segundos antes da 1ª ação no início do corte
    short_rules: dict[str, tuple[float, float, float]] = field(default_factory=dict)
    vertical_layout: str = "crop"
    callouts: bool = False          # contador de abates ("2K", "3K"...) nos cortes
    short_hud: bool = False         # mostra o kill feed no vertical (o recorte central o cortaria)
    # Visual / som
    color: dict[str, float] = field(default_factory=dict)
    audio: dict[str, float] = field(default_factory=dict)
    formats: list[Format] = field(default_factory=list)
    hooks: dict[str, list[str]] = field(default_factory=dict)
    hashtags: list[str] = field(default_factory=list)
    titles: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    def get_format(self, key: str | None) -> Format:
        for f in self.formats:
            if f.key == key:
                return f
        return self.formats[0]


NEUTRAL_COLOR = {
    "black": 0.0,        # nível de preto de entrada (0..0.25) — "levels"
    "white": 1.0,        # nível de branco de entrada (0.75..1)
    "brightness": 0.0,   # -0.3..0.3
    "contrast": 1.0,     # 0.5..1.8
    "gamma": 1.0,        # 0.5..2 (meios-tons)
    "saturation": 1.0,   # 0..2.5
    "vibrance": 0.0,     # -1..1.5 (satura mais o que está pouco saturado)
    "temperature": 0.0,  # -1 (frio) .. 1 (quente)
    "tint": 0.0,         # -1 (verde) .. 1 (magenta)
    "sharpen": 0.0,      # 0..1.5, aplicado na resolução final
}

BASE_AUDIO = {
    "game_volume": 1.0,
    "voice_volume": 1.0,
    "voice_enhance": 1.0,   # redução de ruído, de-esser, presença e compressão na voz
    "loudness": -14.0,      # LUFS integrado do vídeo principal
    "short_loudness": -14.0,
    "compressor": 1.0,      # 0 desliga; segura picos de tiros/explosões
    "highpass": 30.0,       # Hz, corta ronco/subgrave inútil
    "music_volume": 0.22,
    "ducking": 1.0,         # música abaixa sob voz (forte) e sob o jogo (leve)
    "sfx": 0.0,             # whoosh/impacto sintetizados nos lances com câmera lenta
    "fade_in": 0.15,
    "fade_out": 1.0,
}

LOL_REGIONS = [
    Region("anuncio", 0.30, 0.12, 0.40, 0.18, 1.0, "center", "banner"),
    Region("killfeed", 0.80, 0.18, 0.20, 0.30, 0.8, "right", "killfeed"),
    Region("placar", 0.80, 0.00, 0.20, 0.05, 0.4, "right", "score"),
    Region("centro", 0.40, 0.35, 0.20, 0.30, 0.3, "center", "center"),
]

CS2_REGIONS = [
    Region("killfeed", 0.72, 0.05, 0.28, 0.22, 1.0, "right", "killfeed"),
    Region("mira", 0.42, 0.40, 0.16, 0.20, 0.35, "center", "center"),
]


PROFILES: dict[str, Profile] = {
    "free": Profile(
        key="free", label="Modo livre", short_label="Livre",
        description=(
            "Para qualquer vídeo. Usa volume, transientes de áudio, movimento e trocas de "
            "cena para achar os trechos mais intensos. Corrige a cor sem aplicar look e não "
            "coloca efeitos automáticos."
        ),
        weights={"loudness": 0.35, "transient": 0.25, "motion": 0.25, "scene": 0.15},
        pre_roll=3.0, post_roll=3.0, min_clip=3.0, max_clip=30.0, merge_gap=3.0,
        peak_percentile=75.0,
        short_rules={"tiktok": (15, 34, 24), "reels": (12, 30, 20), "shorts": (20, 50, 35),
                     "tiktok60": (61, 90, 70)},
        vertical_layout="blur",
        color=dict(NEUTRAL_COLOR),
        audio=dict(BASE_AUDIO),
        formats=[
            Format("highlights", "Melhores momentos", "Destaques em ordem, com abertura de gancho.",
                   300, 720, 480),
            Format("montage", "Montagem curta", "Só o melhor, com o lance mais forte no final.",
                   60, 180, 120, order="crescendo", teaser=False, context=0.8),
            Format("summary", "Resumo longo", "Mais contexto em volta de cada momento.",
                   900, 1500, 1080, context=2.0),
        ],
        hooks={"default": ["ESPERA O FINAL", "OLHA ISSO"]},
        hashtags=["#gaming", "#highlights"],
        titles=["{label} — melhores momentos", "Os melhores momentos dessa gameplay", "Isso foi INSANO"],
    ),
    "lol": Profile(
        key="lol", label="League of Legends", short_label="LoL",
        description=(
            "Prioriza teamfights e abates: banner de anúncios (Double Kill, Ace...), kill feed, "
            "picos de áudio e ação perto do seu campeão. Corta a tela cinza da morte. Dá mais "
            "contexto antes da luta (o engage) e usa cor mais saturada."
        ),
        weights={"loudness": 0.20, "transient": 0.15, "motion": 0.15, "hud": 0.25, "kill": 0.25},
        regions=LOL_REGIONS,
        death_grey=0.7,
        pre_roll=6.0, post_roll=3.0, min_clip=4.0, max_clip=40.0, merge_gap=5.0,
        min_peak_gap=2.0, peak_percentile=78.0, smooth_seconds=1.5, teaser_seconds=5.0,
        chain_gap=12.0, continuous_gap=4.0, jump_cut_gap=12.0, gap_speed=1.4,
        punch_zoom=1.06, zoom_ease=0.18, slowmo_speed=0.6, slowmo_seconds=1.2, ramp=0.25,
        effects_top_fraction=0.15,
        hook_pre=2.0,
        short_rules={"tiktok": (20, 45, 32), "reels": (15, 35, 25), "shorts": (20, 55, 40),
                     "tiktok60": (61, 90, 70)},
        vertical_layout="crop",
        color={**NEUTRAL_COLOR, "contrast": 1.08, "saturation": 1.18, "sharpen": 0.35},
        audio={**BASE_AUDIO, "sfx": 0.35},
        formats=[
            Format("highlights", "Highlights da partida",
                   "8–12 min: lutas e abates em ordem, abertura com o melhor lance.", 480, 720, 600),
            Format("montage", "Montagem de jogadas",
                   "3–8 min: melhores jogadas, crescendo até a melhor no final.", 180, 480, 300,
                   order="crescendo", teaser=False, context=0.8, max_clip=30),
            Format("summary", "Partida resumida",
                   "15–25 min: a partida contada com contexto entre as lutas.", 900, 1500, 1080,
                   context=2.2, max_clip=60),
        ],
        hooks={
            "fight": ["TEAMFIGHT INSANA", "QUE LUTA É ESSA", "VIRARAM A PARTIDA?"],
            "default": ["ESSE OUTPLAY", "JOGADA LIMPA", "ELE NÃO ESPERAVA ISSO"],
        },
        hashtags=["#leagueoflegends", "#lol", "#lolclips", "#gaming"],
        titles=["{label} | League of Legends Highlights", "Essa partida foi INSANA ({label})",
                "Melhores jogadas — League of Legends"],
    ),
    "cs2": Profile(
        key="cs2", label="Counter-Strike 2", short_label="CS2",
        description=(
            "Prioriza abates: novas entradas no kill feed (as suas têm borda vermelha), tiros e "
            "flicks. Conta abates por round (2K, 3K, 4K, ACE). Clipes secos, cortes entre abates "
            "distantes, câmera lenta com rampa e zoom de impacto nos melhores lances."
        ),
        weights={"loudness": 0.10, "transient": 0.20, "motion": 0.10, "hud": 0.20, "kill": 0.40},
        regions=CS2_REGIONS,
        own_kill_red=True,
        pre_roll=3.0, post_roll=1.5, min_clip=2.5, max_clip=22.0, merge_gap=3.0,
        min_peak_gap=0.8, peak_percentile=82.0, smooth_seconds=0.5, teaser_seconds=3.5,
        # Entre rounds há 7 s de fim de round + 15-20 s de freeze: 25 s separa os rounds.
        # Segurar um ângulo parado por 6-10 s é normal, então só 12 s parado quebra a sequência.
        chain_gap=25.0, chain_break=12.0, round_kills=5, continuous_gap=2.5, jump_cut_gap=7.0, gap_speed=1.6,
        punch_zoom=1.15, zoom_ease=0.12, slowmo_speed=0.5, slowmo_seconds=0.9, ramp=0.2,
        effects_top_fraction=0.25,
        hook_pre=1.0,
        short_rules={"tiktok": (15, 35, 25), "reels": (12, 30, 20), "shorts": (15, 45, 30),
                     "tiktok60": (61, 90, 70)},
        vertical_layout="crop",
        callouts=True,
        short_hud=True,
        color={**NEUTRAL_COLOR, "contrast": 1.12, "saturation": 1.10, "sharpen": 0.5},
        audio={**BASE_AUDIO, "compressor": 1.3, "sfx": 0.5},
        formats=[
            Format("fragmovie", "Frag movie",
                   "1–3 min: 6–10 lances fortes, do bom ao melhor (o melhor por último).",
                   60, 180, 120, order="crescendo", teaser=False, context=0.7, max_clip=14),
            Format("highlights", "Highlights da partida",
                   "6–12 min: rounds decisivos em ordem, abertura com o melhor lance.", 360, 720, 480),
            Format("summary", "Partida resumida",
                   "15–25 min: rounds importantes com mais contexto.", 900, 1500, 1080,
                   context=2.0, max_clip=45),
        ],
        hooks={
            "ACE": ["ACE", "ACE NO CLUTCH", "5 DE 5"],
            "4K": ["4K NO ROUND", "QUASE ACE..."],
            "3K": ["3K LIMPO", "TRIPLE NO ROUND"],
            "2K": ["DOIS DE UMA VEZ", "2 TAPS"],
            "default": ["ESSE FLICK...", "1 TAP", "OLHA ESSA MIRA"],
        },
        hashtags=["#cs2", "#counterstrike", "#cs2clips", "#gaming"],
        titles=["{label} | CS2 Highlights", "FRAG MOVIE — Counter-Strike 2", "Rounds insanos no CS2 ({label})"],
    ),
}


def get_profile(key: str) -> Profile:
    if key not in PROFILES:
        raise KeyError(f"Modo desconhecido: {key!r}. Use um de {list(PROFILES)}")
    return copy.deepcopy(PROFILES[key])


def short_rule(profile: Profile, platform: str) -> tuple[float, float, float]:
    return profile.short_rules.get(platform) or PROFILES["free"].short_rules[platform]


def public_profiles() -> list[dict]:
    """Resumo dos modos para a interface (formatos e regras de duração)."""
    out = []
    for p in PROFILES.values():
        out.append({
            "key": p.key,
            "label": p.label,
            "short_label": p.short_label,
            "description": p.description,
            "formats": [asdict(f) for f in p.formats],
            "short_rules": {k: {"min": v[0], "max": v[1], "ideal": v[2]} for k, v in p.short_rules.items()},
            "regions": [asdict(r) for r in p.regions],
            "own_kill_red": p.own_kill_red,
            "callouts": p.callouts,
            "short_hud": p.short_hud,
            "vertical_layout": p.vertical_layout,
            "color": p.color,
            "audio": p.audio,
        })
    return out
