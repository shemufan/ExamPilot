FROM ghcr.io/astral-sh/uv:0.9.17 AS uv
FROM python:3.12.12-slim-bookworm
COPY --from=uv /uv /usr/local/bin/uv
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-chi-sim tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations
RUN groupadd --gid 10001 exampilot && useradd --uid 10001 --gid 10001 --create-home exampilot \
    && mkdir -p /data/uploads /models/multilingual-e5-small \
    && chown -R exampilot:exampilot /data /models
ENV PATH="/app/.venv/bin:$PATH"
USER exampilot
EXPOSE 8000
CMD ["uvicorn", "app.entrypoints.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--loop", "app.infrastructure.db.session:create_event_loop", "--no-access-log"]
