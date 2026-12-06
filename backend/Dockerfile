FROM python:3.14-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /usr/local/bin/uv

ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY backend/src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.14-slim AS runtime
ENV PATH="/app/backend/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DOGHOUSE_FRONTEND_DIR=/app/frontend

RUN groupadd --gid 10001 doghouse \
    && useradd --uid 10001 --gid 10001 --no-create-home doghouse
WORKDIR /app/backend
COPY --from=build /app/backend/.venv ./.venv
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
COPY frontend /app/frontend

USER 10001:10001
EXPOSE 8080
CMD ["uvicorn", "doghouse.main:app", "--host", "0.0.0.0", "--port", "8080"]
