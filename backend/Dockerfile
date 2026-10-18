FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

# Keep the virtualenv outside /app so the source bind mount doesn't hide it.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

WORKDIR /app

# libatomic1: the Node runtime pyright (the dev type checker) downloads needs it.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml uv.lock ./
# --locked: install exactly what uv.lock says, and fail if it is out of date (review S14).
RUN uv sync --locked --no-install-project

COPY . .

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
