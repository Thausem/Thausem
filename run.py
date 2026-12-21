"""Inicia o Thausem Editor.

No próprio PC:      python run.py                 (abre o navegador em http://127.0.0.1:8765)
Num servidor:       THAUSEM_PASSWORD=... python run.py --host 0.0.0.0 --no-browser
Com Docker:         docker compose up -d --build  (veja docs/DEPLOY.md)

Toda a configuração é por variáveis de ambiente THAUSEM_* (veja .env.example).
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import threading
import webbrowser


def main() -> None:
    ap = argparse.ArgumentParser(description="Thausem Editor")
    ap.add_argument("--host", default=os.environ.get("THAUSEM_HOST", "127.0.0.1"),
                    help="0.0.0.0 para aceitar conexões de outras máquinas (use senha!)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("THAUSEM_PORT", "8765")))
    ap.add_argument("--no-browser", action="store_true", help="não abre o navegador")
    args = ap.parse_args()

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        sys.exit("FFmpeg não encontrado. Instale o FFmpeg (6.0 ou mais novo) e deixe ffmpeg/ffprobe no PATH.")

    public = args.host not in ("127.0.0.1", "localhost", "::1")
    if public and not os.environ.get("THAUSEM_PASSWORD"):
        print("AVISO: o editor está aberto para a rede SEM senha. Defina THAUSEM_PASSWORD.", file=sys.stderr)

    import uvicorn

    url = f"http://{'127.0.0.1' if args.host in ('0.0.0.0', '::') else args.host}:{args.port}"
    if not args.no_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    where = (f"escutando em {args.host}:{args.port} (acesse pelo endereço/domínio do servidor)"
             if public else f"rodando em {url}")
    print(f"Thausem Editor {where}", flush=True)
    uvicorn.run("thausem.server:app", host=args.host, port=args.port,
                log_level=os.environ.get("THAUSEM_LOG_LEVEL", "warning"),
                timeout_keep_alive=30)


if __name__ == "__main__":
    main()
