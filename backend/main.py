"""FastAPI application entry point for the MarketPulse streaming console.

Wires the durable, Postgres-backed graph and the run endpoints:

  - lifespan opens an async psycopg pool, builds an AsyncPostgresSaver,
    runs its .setup() once, and compiles the agent graph against it — so a run
    interrupted in one HTTP request can be resumed in another.
  - backend.runs contributes POST /runs, GET /runs/{threadId}/stream (SSE),
    and POST /runs/{threadId}/resume.

The agent core is untouched: build_graph() simply accepts the injected
checkpointer (defaulting to MemorySaver for the CLI / Streamlit).

Run locally (needs Postgres up on the DATABASE_URL host/port — 5433 by default):
    uv run uvicorn backend.main:app --reload --port 8000
"""

from __future__ import annotations

import os
import sys
import structlog
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import config
from . import observability as obs
from .runs import router as runs_router

log = structlog.get_logger(__name__)


def _checkpointer_kind() -> str:
    """Decide which checkpointer to use.

    `MARKETPULSE_CHECKPOINTER` = postgres | memory | auto (default auto).

    On `auto` we use durable Postgres everywhere EXCEPT native Windows. There,
    the two things the backend must do can't share one asyncio loop:
      - AsyncPostgresSaver (async psycopg) requires the SelectorEventLoop;
      - the agent's MCP servers are stdio subprocesses, and subprocess spawning
        (anyio.open_process) requires the ProactorEventLoop.
    The graph must run on Proactor for MCP to work, so on native Windows we fall
    back to an in-process MemorySaver. This still supports single-process
    interrupt/resume; durable Postgres engages automatically on Linux (the
    docker-compose finish line), where the default loop does both. See IDEAS.md
    for the cross-thread option that would restore Postgres on Windows too.
    """
    override = os.getenv("MARKETPULSE_CHECKPOINTER", "auto").lower()
    if override in ("postgres", "memory"):
        return override
    return "memory" if sys.platform == "win32" else "postgres"


async def _build_postgres_graph(app: FastAPI) -> None:
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from psycopg_pool import AsyncConnectionPool

    from .graph_runtime import build_runtime_graph

    if not config.DATABASE_URL:
        raise RuntimeError(
            "DATABASE_URL is not set. The Postgres checkpointer needs it. Copy "
            ".env.example to .env (host port defaults to 5433)."
        )

    # autocommit=True + prepare_threshold=0 is the langgraph-recommended pool
    # config for AsyncPostgresSaver. open=False + explicit open() avoids the
    # psycopg_pool constructor-open deprecation warning.
    pool = AsyncConnectionPool(
        conninfo=config.DATABASE_URL,
        max_size=10,
        open=False,
        kwargs={"autocommit": True, "prepare_threshold": 0},
    )
    await pool.open()
    saver = AsyncPostgresSaver(pool)
    await saver.setup()  # idempotent: creates checkpoint tables if absent

    app.state.pool = pool
    app.state.saver = saver
    app.state.graph = build_runtime_graph(saver)
    log.info("backend_ready", checkpointer="AsyncPostgresSaver", durable=True)


def _build_memory_graph(app: FastAPI) -> None:
    from langgraph.checkpoint.memory import MemorySaver

    from .graph_runtime import build_runtime_graph

    app.state.pool = None
    app.state.saver = None
    app.state.graph = build_runtime_graph(MemorySaver())
    log.warning(
        "backend_ready_memory_checkpointer",
        checkpointer="MemorySaver",
        durable=False,
        reason=(
            "native-Windows event-loop conflict (async psycopg needs Selector; "
            "MCP stdio subprocess needs Proactor). Durable Postgres engages on "
            "Linux/docker-compose. Set MARKETPULSE_CHECKPOINTER=postgres to force."
        ),
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Build the checkpointer + compile the graph once per process."""
    app.state.pool = None
    app.state.runs = {}

    if _checkpointer_kind() == "postgres":
        await _build_postgres_graph(app)
    else:
        _build_memory_graph(app)

    obs.init_observability()  # Langfuse if LANGFUSE_* keys are set; else no-op

    try:
        yield
    finally:
        if app.state.pool is not None:
            await app.state.pool.close()
        obs.shutdown()
        log.info("backend_shutdown")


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

app.include_router(runs_router)


@app.get("/health", tags=["meta"])
async def health() -> dict[str, str]:
    """Liveness probe. Confirms the API process is up (does not touch the DB
    or the graph)."""
    return {"status": "ok", "service": "marketpulse-backend", "version": "0.1.0"}
