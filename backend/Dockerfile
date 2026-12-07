# ValYou API and worker image (same image, different command).
FROM python:3.11-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir uv==0.8.17
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --extra postgres --no-install-project
COPY backend/ ./
RUN uv sync --frozen --no-dev --extra postgres
ENV PATH="/app/backend/.venv/bin:$PATH" \
    VALYOU_DATA_DIR=/app/data \
    VALYOU_ARTIFACT_DIR=/app/models/artifacts \
    VALYOU_METADATA_DIR=/app/models/metadata
RUN useradd --create-home --uid 1000 valyou && mkdir -p /app/data /app/models/artifacts /app/models/metadata && chown -R valyou /app
USER valyou
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/live')"
CMD ["uvicorn", "valyou.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
