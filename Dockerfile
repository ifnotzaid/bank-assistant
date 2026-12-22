FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /bin/uv
WORKDIR /src
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/opt/venv
# Dependencies first, so a code change does not reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.12-slim
RUN useradd --uid 1000 --create-home app
WORKDIR /app
COPY --from=build /opt/venv /opt/venv
COPY data/docs ./data/docs
COPY data/embeddings.npz ./data/embeddings.npz
COPY eval/results.json ./eval/results.json
RUN mkdir -p var && chown app:app var
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    BANK_ASSISTANT_HOME=/app \
    INDEX_DIR=/app/var/index \
    LOG_DIR=/app/var/logs \
    HOST=0.0.0.0 \
    PORT=8000 \
    LOG_TEXT=false
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
    CMD ["python", "-c", "import os, urllib.request as u; u.urlopen(f\"http://127.0.0.1:{os.environ['PORT']}/api/health\", timeout=4)"]
CMD ["bank-assistant"]
