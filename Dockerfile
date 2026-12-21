FROM node:22-bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pip python3-venv ffmpeg chromium ca-certificates curl fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY package.json ./
RUN PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD=1 npm install --omit=dev

COPY requirements.txt ./
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt huggingface_hub
ENV PATH=/opt/venv/bin:$PATH

ARG WHISPER=Systran/faster-whisper-medium
ARG TRADUCTION=gaudi/opus-mt-fr-en-ctranslate2
RUN python3 -c "from huggingface_hub import snapshot_download as d; d('${WHISPER}', local_dir='/modeles/whisper'); d('${TRADUCTION}', local_dir='/modeles/fr-en')"

COPY moteur ./moteur
COPY service ./service

ENV CHROME_PATH=/usr/bin/chromium \
    NODE_PATH=/app/node_modules \
    MPH_WHISPER=/modeles/whisper \
    MPH_TRADUCTION=/modeles/fr-en \
    RESUMES_DONNEES=/donnees \
    PORT=3008
VOLUME /donnees
EXPOSE 3008
CMD ["python3", "service/serveur.py"]
