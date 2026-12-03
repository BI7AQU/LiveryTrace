# ---------- stage 1: build the SPA ----------
FROM node:22-alpine AS ui
ARG NPM_REGISTRY=https://registry.npmjs.org
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm config set registry ${NPM_REGISTRY} \
 && npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------- stage 2: runtime ----------
FROM python:3.12-slim
ARG PIP_INDEX_URL=https://pypi.org/simple
# Match the container user to the owner of the bind-mounted data directory.
# Default 10001 keeps the old behaviour; set LT_UID/LT_GID in .env if your
# ./data is owned by another uid (e.g. 1000 on most Linux desktops).
ARG APP_UID=10001
ARG APP_GID=10001

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    LT_DATA_DIR=/data \
    LT_STATIC_DIR=/app/static \
    TZ=Asia/Shanghai

WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -i ${PIP_INDEX_URL} -r requirements.txt

COPY backend/app ./app
COPY backend/docker-entrypoint.py /usr/local/bin/docker-entrypoint.py
COPY --from=ui /ui/dist ./static

RUN groupadd -g ${APP_GID} app \
 && useradd -m -u ${APP_UID} -g ${APP_GID} app \
 && mkdir -p /data \
 && chown -R app:app /data /app

# Runtime identity is applied by the entrypoint: it starts as root, fixes the
# ownership of the mounted data dirs, then drops to APP_UID/APP_GID. That way a
# root-owned ./data no longer causes a restart loop.
ENV APP_UID=${APP_UID} \
    APP_GID=${APP_GID}

ENTRYPOINT ["python", "/usr/local/bin/docker-entrypoint.py"]

VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status==200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
