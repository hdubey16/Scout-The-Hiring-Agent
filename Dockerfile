# Talent Market Scout: one image serving the FastAPI API and the built React app.
#   docker build -t scout .
#   docker run -p 8000:8000 --env-file .env scout
# Keys are runtime env vars (platform secrets); none are baked into the image.

# ---- 1. Build the frontend -------------------------------------------------
FROM node:22.12-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- 2. Python runtime ---------------------------------------------------------
FROM python:3.12-slim AS app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000
WORKDIR /app
COPY requirements.txt ./
COPY backend/ ./backend/
RUN pip install -r requirements.txt
COPY --from=web /web/dist ./frontend/dist

# Non-root user; state (checkpoints, cache, outputs) lives in the container's
# writable layer, so it survives restarts of the process but not redeploys.
RUN useradd --create-home scout && chown -R scout /app
USER scout
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/api/health')"
CMD ["sh", "-c", "uvicorn api.main:app --app-dir backend --host 0.0.0.0 --port ${PORT}"]
