"""FastAPI application entry point for the MarketPulse streaming console.

Phase 0 (scaffold): a runnable skeleton — health check + CORS only. No agent
code is imported yet, so the app starts instantly and cannot break the graph.

Phase 1 will add, in this same app:
  - POST /runs                     -> create a thread_id (no execution)
  - GET  /runs/{threadId}/stream   -> SSE: execute graph, emit typed events
  - POST /runs/{threadId}/resume   -> resume a checkpointed run after HITL

and will initialize the AsyncPostgresSaver-backed compiled graph inside the
lifespan handler below (so the durable checkpointer is set up once per process).

Run locally:
    uv run uvicorn backend.main:app --reload --port 8000
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import config


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Process-lifetime setup/teardown.

    Phase 1 hook: build the compiled graph with an AsyncPostgresSaver here
    (open the connection pool, run checkpointer .setup() once) and stash it on
    app.state so request handlers reuse a single durable checkpointer. Nothing
    to do yet in the scaffold.
    """
    yield


app = FastAPI(
    title="MarketPulse API",
    version="0.1.0",
    summary="Streaming multi-agent equity-research console backend.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["meta"])
async def health() -> dict[str, str]:
    """Liveness probe. Confirms the API process is up (does not touch the DB
    or the graph — that check lands with the Phase 1 run endpoints)."""
    return {"status": "ok", "service": "marketpulse-backend", "version": "0.1.0"}
