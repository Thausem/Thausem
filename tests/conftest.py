import os
import sys
import tempfile
from pathlib import Path

import pytest

# A configuração do servidor é lida quando ele é importado: define antes de qualquer teste.
os.environ.update(THAUSEM_WORKSPACE=tempfile.mkdtemp(prefix="thausem-test-"), THAUSEM_PASSWORD="segredo",
                  THAUSEM_WHISPER_MODEL="tiny", THAUSEM_RENDER_WORKERS="1")
# Nenhum teste fala com a Anthropic de verdade, nem se a máquina tiver uma conta conectada.
for _k in ("THAUSEM_AI", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
    os.environ.pop(_k, None)
os.environ["ANTHROPIC_CONFIG_DIR"] = tempfile.mkdtemp(prefix="thausem-sem-conta-")

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))

from make_sample import make_sample  # noqa: E402

from thausem import analysis, media  # noqa: E402
from thausem.profiles import PROFILES  # noqa: E402

# Abates em tempos conhecidos (rounds a mais de 25 s um do outro):
# um abate isolado, um 3K (40 / 41,5 / 47) e um 2K (80 / 92).
KILLS = [8.0, 40.0, 41.5, 47.0, 80.0, 92.0]
DURATION = 100.0


@pytest.fixture(scope="session")
def cs2_sample(tmp_path_factory) -> Path:
    p = tmp_path_factory.mktemp("media") / "cs2.mp4"
    make_sample(str(p), DURATION, KILLS, size="640x360")
    return p


@pytest.fixture(scope="session")
def cs2(cs2_sample):
    """(info, análise) do vídeo sintético tipo CS2."""
    info = media.probe(cs2_sample)
    return info, analysis.analyze(cs2_sample, info, list(PROFILES.values()))


@pytest.fixture(scope="session")
def grey_sample(tmp_path_factory) -> Path:
    """Vídeo com tela cinza (morte no LoL) entre 20 e 32 s."""
    p = tmp_path_factory.mktemp("media") / "lol_grey.mp4"
    make_sample(str(p), 48.0, [8.0, 40.0], size="640x360", grey=[(20.0, 32.0)])
    return p
