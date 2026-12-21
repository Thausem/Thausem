"""Encontra o FFmpeg ou, no Windows, baixa sozinho na primeira execução.

O FFmpeg baixado fica em `tools/ffmpeg/` dentro da pasta do editor (não mexe
no sistema). Em macOS e Linux o FFmpeg vem do gerenciador de pacotes.
"""

from __future__ import annotations

import os
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools" / "ffmpeg"
WINDOWS_URLS = [
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
    "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
]


def _exe(name: str) -> str:
    return name + (".exe" if os.name == "nt" else "")


def find() -> tuple[str, str] | None:
    """(ffmpeg, ffprobe) já disponíveis: variável de ambiente, pasta tools/ ou PATH."""
    env_ff, env_fp = os.environ.get("THAUSEM_FFMPEG"), os.environ.get("THAUSEM_FFPROBE")
    if env_ff and env_fp and Path(env_ff).exists() and Path(env_fp).exists():
        return env_ff, env_fp
    local_ff, local_fp = TOOLS / _exe("ffmpeg"), TOOLS / _exe("ffprobe")
    if local_ff.exists() and local_fp.exists():
        return str(local_ff), str(local_fp)
    ff, fp = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if ff and fp:
        return ff, fp
    return None


def _use(pair: tuple[str, str]) -> None:
    os.environ["THAUSEM_FFMPEG"], os.environ["THAUSEM_FFPROBE"] = pair
    folder = str(Path(pair[0]).parent)
    if folder not in os.environ.get("PATH", "").split(os.pathsep):
        os.environ["PATH"] = folder + os.pathsep + os.environ.get("PATH", "")


def extract(zip_path: Path, dest: Path) -> tuple[str, str]:
    """Tira só ffmpeg(.exe) e ffprobe(.exe) do zip de uma build do FFmpeg."""
    dest.mkdir(parents=True, exist_ok=True)
    wanted = {_exe("ffmpeg"), _exe("ffprobe"), "ffmpeg.exe", "ffprobe.exe"}
    found: dict[str, Path] = {}
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            name = info.filename.replace("\\", "/").rsplit("/", 1)[-1]
            if name in wanted and "/bin/" in "/" + info.filename.replace("\\", "/"):
                out = dest / name
                with z.open(info) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst, 1024 * 1024)
                found[name.removesuffix(".exe")] = out
    if "ffmpeg" not in found or "ffprobe" not in found:
        raise RuntimeError("o arquivo baixado não tem ffmpeg e ffprobe")
    return str(found["ffmpeg"]), str(found["ffprobe"])


def download(url: str, dest: Path, log: Callable[[str], None]) -> None:
    tmp = dest.with_suffix(".part")
    req = urllib.request.Request(url, headers={"User-Agent": "thausem-editor"})
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done, last = 0, -1
        while chunk := r.read(1024 * 1024):
            f.write(chunk)
            done += len(chunk)
            if total:
                pct = int(done * 100 / total)
                if pct // 10 != last:
                    last = pct // 10
                    log(f"  baixando o FFmpeg... {pct}% ({done // 2**20} de {total // 2**20} MB)")
    tmp.replace(dest)


def ensure(log: Callable[[str], None] = print) -> bool:
    """Deixa o FFmpeg pronto para o editor. Devolve False se não deu."""
    pair = find()
    if pair:
        _use(pair)
        return True
    if os.name != "nt":
        return False
    log("FFmpeg não encontrado: baixando (só na primeira vez, ~200 MB)...")
    TOOLS.mkdir(parents=True, exist_ok=True)
    zip_path = TOOLS / "ffmpeg.zip"
    for url in WINDOWS_URLS:
        try:
            download(url, zip_path, log)
            pair = extract(zip_path, TOOLS)
            zip_path.unlink(missing_ok=True)
            _use(pair)
            log("FFmpeg pronto.")
            return True
        except Exception as exc:  # noqa: BLE001
            log(f"  não deu com {url.split('/')[2]}: {exc}")
            zip_path.unlink(missing_ok=True)
            zip_path.with_suffix(".part").unlink(missing_ok=True)
    return False


if __name__ == "__main__":
    sys.exit(0 if ensure() else 1)
