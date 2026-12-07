# Stage 1: Build React PWA frontend
FROM node:20-alpine AS frontend-builder
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm install
COPY frontend/ ./
RUN npm run build

# Stage 2: Python backend + Tesseract OCR + ffmpeg + faster-whisper
FROM python:3.11-slim
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    tesseract-ocr \
    tesseract-ocr-eng \
    openssl \
    libglib2.0-0 \
    libgomp1 \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Pre-download tiny.en Whisper model into /app/models for instant startup
RUN mkdir -p /app/models && \
    python -c "from faster_whisper import WhisperModel; WhisperModel('tiny.en', device='cpu', compute_type='int8', download_root='/app/models')"

COPY backend/ /app/
COPY --from=frontend-builder /frontend/dist /app/static

ENV PYTHONUNBUFFERED=1 \
    OMP_THREAD_LIMIT=1 \
    DATA_DIR=/data \
    MODELS_DIR=/app/models \
    STATIC_DIR=/app/static \
    WHISPER_MODEL=tiny.en \
    HTTP_PORT=8080 \
    HTTPS_PORT=8443 \
    CERT_HOST_IP=127.0.0.1

RUN mkdir -p /data

EXPOSE 8080 8443

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8080/api/health || exit 1

CMD ["python", "run_server.py"]
