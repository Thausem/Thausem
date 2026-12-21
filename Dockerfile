# Thausem Editor: imagem para servidor (Linux, CPU; NVENC opcional).
# FFmpeg 6.1 e Python 3.12 do Ubuntu 24.04 (a mesma base usada nos testes).
FROM ubuntu:24.04

# 1 = inclui legendas automáticas (faster-whisper, ~300 MB a mais na imagem)
ARG WITH_CAPTIONS=1
# Baixa um modelo de fala já na imagem (ex.: base, small). Vazio = baixa no 1º uso.
ARG PRELOAD_WHISPER=""
# 1 = inclui o extra opcional de comandos com o Claude (desligado por padrão; THAUSEM_AI=on liga)
ARG WITH_AI=0

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/opt/venv/bin:$PATH \
    THAUSEM_WORKSPACE=/data \
    THAUSEM_WHISPER_DIR=/opt/whisper \
    NVIDIA_DRIVER_CAPABILITIES=compute,video,utility

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg python3 python3-venv ca-certificates tini \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt requirements-captions.txt requirements-ai.txt ./
RUN python3 -m venv /opt/venv \
 && pip install --no-cache-dir -r requirements.txt \
 && if [ "$WITH_CAPTIONS" = "1" ]; then pip install --no-cache-dir -r requirements-captions.txt; fi \
 && if [ "$WITH_AI" = "1" ]; then pip install --no-cache-dir -r requirements-ai.txt; fi \
 && mkdir -p /opt/whisper \
 && if [ -n "$PRELOAD_WHISPER" ] && [ "$WITH_CAPTIONS" = "1" ]; then \
      python3 -c "from faster_whisper import WhisperModel; WhisperModel('$PRELOAD_WHISPER', device='cpu', compute_type='int8', download_root='/opt/whisper')"; \
    fi

COPY thausem ./thausem
COPY run.py ./

# A imagem do Ubuntu 24.04 já traz o usuário "ubuntu" com UID 1000.
RUN (userdel --remove ubuntu 2>/dev/null || true) \
 && useradd --create-home --uid 1000 thausem \
 && mkdir -p /data \
 && chown -R thausem:thausem /data /opt/whisper
USER thausem
VOLUME ["/data"]
EXPOSE 8765

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health', timeout=4)" || exit 1

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python3", "run.py", "--host", "0.0.0.0", "--port", "8765", "--no-browser"]
