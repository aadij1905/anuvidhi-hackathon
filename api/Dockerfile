# Build from the repo root (docker build -f api/Dockerfile .) so the image carries data/ (rates, seed bills, LLM cache).
FROM python:3.11-slim
WORKDIR /srv
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
COPY api/pyproject.toml .
RUN mkdir app && touch app/__init__.py && pip install --no-cache-dir . && rm -rf app
COPY api/app app
COPY data /data
ENV PYTHONUNBUFFERED=1 DATA_DIR=/data RUNTIME_DIR=/runtime PORT=8000
# Render/Railway/Fly pass $PORT
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
