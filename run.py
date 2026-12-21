"""Inicia o Thausem Editor: python run.py [--port 8765] [--no-browser]"""

from __future__ import annotations

import argparse
import shutil
import sys
import threading
import webbrowser


def main() -> None:
    ap = argparse.ArgumentParser(description="Thausem Editor")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        sys.exit("FFmpeg não encontrado. Instale o FFmpeg e deixe ffmpeg/ffprobe no PATH.")

    import uvicorn

    url = f"http://{args.host}:{args.port}"
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"Thausem Editor rodando em {url}")
    uvicorn.run("thausem.server:app", host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
