FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

FROM python:3.12-slim AS builder

COPY --from=uv /uv /uvx /bin/
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.12-slim AS runtime

COPY --from=uv /uv /uvx /bin/
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    IMAGE_DIRECTORY=/images \
    LOG_DIRECTORY=/logs

WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY main.py .
COPY backend ./backend

RUN mkdir -p /images /logs && chmod 755 /images /logs

EXPOSE 8000
CMD ["/app/.venv/bin/python", "main.py"]
