#!/usr/bin/env bash
# Thausem Editor: prepara tudo na primeira vez e abre o editor no navegador.
# macOS: clique duas vezes em "Iniciar-Thausem.command". Linux: bash iniciar.sh
set -e
cd "$(dirname "$0")"
export PYTHONUTF8=1

echo "============================================"
echo "  Thausem Editor"
echo "============================================"

PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
    PY="$c"; break
  fi
done
if [ -z "$PY" ]; then
  echo "Precisa do Python 3.10 ou mais novo."
  if [ "$(uname)" = "Darwin" ]; then
    echo "Instale em https://www.python.org/downloads/ (ou: brew install python) e abra este arquivo de novo."
  else
    echo "Instale com: sudo apt install python3 python3-venv"
  fi
  read -r -p "Aperte Enter para sair." _ || true
  exit 1
fi

if ! command -v ffmpeg >/dev/null 2>&1 || ! command -v ffprobe >/dev/null 2>&1; then
  if [ "$(uname)" = "Darwin" ] && command -v brew >/dev/null 2>&1; then
    echo "Instalando o FFmpeg (só na primeira vez)..."
    brew install ffmpeg
  else
    echo "Precisa do FFmpeg."
    if [ "$(uname)" = "Darwin" ]; then
      echo "Instale o Homebrew (https://brew.sh) e depois rode: brew install ffmpeg"
    else
      echo "Instale com: sudo apt install ffmpeg"
    fi
    read -r -p "Aperte Enter para sair." _ || true
    exit 1
  fi
fi

if [ ! -x .venv/bin/python ]; then
  echo "Preparando o editor pela primeira vez. Isso leva alguns minutos..."
  "$PY" -m venv .venv
fi
.venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt
if [ ! -f .venv/legendas.ok ]; then
  echo "Instalando as legendas automáticas (opcional)..."
  .venv/bin/python -m pip install --disable-pip-version-check -q -r requirements-captions.txt || true
  touch .venv/legendas.ok
fi
exec .venv/bin/python run.py
