# syntax=docker/dockerfile:1
# Single-container ValYou for hosts that run one image (Cloud Run): nginx
# (web + /api proxy) on $PORT, the API and the job worker on SQLite. Real data is downloaded and
# models are trained at build time, so every restart (these hosts have ephemeral disks) starts
# from a complete snapshot. Run exactly one instance: each container has its own SQLite database.
FROM node:22-alpine AS web
WORKDIR /web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci --ignore-scripts
COPY apps/web/ ./
RUN npm run build

FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 nginx \
    && rm -rf /var/lib/apt/lists/* && pip install --no-cache-dir uv==0.8.17
# Spaces run the container as uid 1000; build as that user so the data it writes stays writable.
RUN useradd --create-home --uid 1000 valyou && mkdir -p /app/backend /app/data /app/models/artifacts && chown -R valyou /app
USER valyou
WORKDIR /app/backend
COPY --chown=valyou backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY --chown=valyou backend/ ./
COPY --chown=valyou models/metadata/ /app/models/metadata/
RUN uv sync --frozen --no-dev
ENV PATH="/app/backend/.venv/bin:$PATH" \
    VALYOU_DATA_MODE=historical \
    VALYOU_DATABASE_URL=sqlite:////app/data/valyou.db \
    VALYOU_DATA_DIR=/app/data \
    VALYOU_ARTIFACT_DIR=/app/models/artifacts \
    VALYOU_METADATA_DIR=/app/models/metadata \
    VALYOU_ENABLE_TORCH=false \
    VALYOU_ADMIN_TOKEN= \
    VALYOU_SIM_MAX_DRAWS=5000 \
    VALYOU_SIM_MAX_RUNTIME_S=30 \
    PORT=8080
# The optional Kaggle token arrives as a build secret: it extends NBA coverage to 2025-26 and
# carries the MLB salaries. It lives only in this RUN step's shell and is never written to a layer. Without it the build uses the GitHub-hosted sources only.
RUN --mount=type=secret,id=kaggle,uid=1000 \
    mkdir -p /app/data /app/models/artifacts \
    && export VALYOU_KAGGLE_API_TOKEN="$(cat /run/secrets/kaggle 2>/dev/null || true)" \
    && valyou bootstrap \
    && (valyou nfl-build || echo "NFL build skipped: the NFL pages will say the data is not loaded") \
    && (valyou mlb-build || echo "MLB build skipped (salaries need the Kaggle token): the MLB pages will say the data is not loaded") \
    && rm -rf /app/data/raw  # downloads are only needed for ingestion; a smaller image starts faster
COPY --from=web --chown=valyou /web/dist /app/web
COPY --chown=valyou deploy/container/nginx.conf /app/nginx.conf
COPY --chown=valyou deploy/container/start.sh /app/start.sh
EXPOSE 8080
CMD ["sh", "/app/start.sh"]
