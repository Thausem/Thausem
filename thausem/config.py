"""Configuração por variáveis de ambiente (veja .env.example)."""

from __future__ import annotations

import hashlib
import hmac
import os
from dataclasses import dataclass
from pathlib import Path


def _bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    if v is None or v.strip() == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on", "sim")


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    workspace: Path
    password: str              # vazio = sem login (uso local)
    allow_local_paths: bool    # permite abrir arquivo pelo caminho do servidor (só uso local!)
    always_proxy: bool         # sempre gerar proxy leve para a prévia (recomendado na web)
    proxy_height: int
    max_upload_gb: float
    project_ttl_days: float    # 0 = nunca apagar projetos antigos
    encoder: str               # auto | libx264 | h264_nvenc | h264_qsv | h264_videotoolbox
    whisper_model: str         # tiny | base | small | medium | large-v3
    whisper_device: str        # cpu | cuda | auto
    render_workers: int
    analysis_workers: int
    trust_proxy: bool          # atrás de proxy reverso (Caddy/nginx): confia em X-Forwarded-*
    whisper_dir: Path          # onde ficam os modelos de fala baixados

    @property
    def projects_dir(self) -> Path:
        return self.workspace / "projects"

    @property
    def uploads_dir(self) -> Path:
        return self.workspace / "uploads"

    @property
    def cache_dir(self) -> Path:
        return self.workspace / "cache"

    @property
    def auth_required(self) -> bool:
        return bool(self.password)

    def session_token(self) -> str:
        """Valor do cookie de sessão (muda se a senha mudar)."""
        return hmac.new(self.password.encode(), b"thausem-session-v1", hashlib.sha256).hexdigest()

    def check_token(self, token: str | None) -> bool:
        if not self.auth_required:
            return True
        if not token:
            return False
        return hmac.compare_digest(token, self.session_token()) or hmac.compare_digest(token, self.password)


def load_settings() -> Settings:
    ws = Path(os.environ.get("THAUSEM_WORKSPACE", Path.cwd() / "workspace")).expanduser().resolve()
    s = Settings(
        workspace=ws,
        password=os.environ.get("THAUSEM_PASSWORD", ""),
        allow_local_paths=_bool("THAUSEM_ALLOW_LOCAL_PATHS", False),
        always_proxy=_bool("THAUSEM_ALWAYS_PROXY", True),
        proxy_height=_int("THAUSEM_PROXY_HEIGHT", 540),
        max_upload_gb=_float("THAUSEM_MAX_UPLOAD_GB", 20.0),
        project_ttl_days=_float("THAUSEM_PROJECT_TTL_DAYS", 0.0),
        encoder=os.environ.get("THAUSEM_ENCODER", "auto"),
        whisper_model=os.environ.get("THAUSEM_WHISPER_MODEL", "small"),
        whisper_device=os.environ.get("THAUSEM_WHISPER_DEVICE", "auto"),
        render_workers=max(1, _int("THAUSEM_RENDER_WORKERS", 1)),
        analysis_workers=max(1, _int("THAUSEM_ANALYSIS_WORKERS", 1)),
        trust_proxy=_bool("THAUSEM_TRUST_PROXY", False),
        whisper_dir=Path(os.environ.get("THAUSEM_WHISPER_DIR") or ws / "cache" / "whisper").expanduser(),
    )
    for d in (s.projects_dir, s.uploads_dir, s.cache_dir):
        d.mkdir(parents=True, exist_ok=True)
    return s
