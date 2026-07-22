# syntax=docker/dockerfile:1

# MarketPulse streaming backend — FastAPI + the LangGraph agent.
#
# Note this image runs on Linux, which is exactly why the durable
# AsyncPostgresSaver checkpointer (and the Postgres audit/memo writes) work
# here: on native Windows, async psycopg needs the Selector event loop while
# MCP stdio subprocesses need the Proactor loop, so the backend falls back to an
# in-process MemorySaver there. See backend/main.py:_checkpointer_kind.

FROM python:3.12-slim

# The agent launches its MCP servers as stdio subprocesses: yelp via `uv run`,
# and sec-edgar / fred via `docker run`. The docker CLI below talks to the HOST
# daemon through the socket that docker-compose mounts into this container.
COPY --from=docker:cli /usr/local/bin/docker /usr/local/bin/docker

# uv from PyPI (rather than the ghcr.io image, which needs registry auth on some
# Docker setups).
RUN pip install --no-cache-dir uv

WORKDIR /app

ENV UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    UV_FROZEN=1 \
    PYTHONUNBUFFERED=1

# Dependency layer first so source edits don't invalidate the resolved env.
# README.md is required because pyproject declares it as the project readme.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

# Project source. All four packages listed in pyproject's hatch wheel target
# must be present for the project install to build.
COPY agent/ ./agent/
COPY backend/ ./backend/
COPY mcp_servers/ ./mcp_servers/
COPY reviewer_ui/ ./reviewer_ui/
RUN uv sync --frozen --no-dev

EXPOSE 8000

# Single worker on purpose: the run registry in backend/runs.py is in-process
# (graph state itself is durable in Postgres).
CMD ["uv", "run", "--no-sync", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
