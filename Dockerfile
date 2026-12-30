FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8080 \
    DOWNLOAD_DIR=/app/downloads \
    DATABASE_URL=sqlite:////app/data/mediaflow.db

# Install FFmpeg, Node.js (yt-dlp JS runtime), and curl
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    nodejs \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user for container security
RUN groupadd --gid 10001 appgroup && \
    useradd --uid 10001 --gid appgroup --shell /bin/false --create-home appuser

WORKDIR /app

COPY requirements.txt .
RUN pip install --upgrade pip && \
    pip install -r requirements.txt && \
    pip install --upgrade "yt-dlp[default]"

COPY --chown=appuser:appgroup . .

RUN mkdir -p /app/downloads/Audio /app/downloads/Video /app/data && \
    chown -R appuser:appgroup /app/downloads /app/data && \
    chmod -R 755 /app/downloads /app/data

USER appuser

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD sh -c 'curl -f http://localhost:${PORT:-8080}/api/health || exit 1'

CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips='*'"]
