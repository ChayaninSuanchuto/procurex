# One image for the API, the dashboard and the one-off init job.
FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/
ENV UV_PYTHON_DOWNLOADS=0 UV_LINK_MODE=copy UV_NO_DEV=1
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project
COPY src src
RUN uv sync --locked --no-editable

FROM python:3.12-slim
RUN useradd --create-home app
WORKDIR /app
COPY --from=build /app/.venv .venv
COPY alembic.ini .
COPY migrations migrations
COPY dashboard dashboard
RUN mkdir models && chown app models
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER app
