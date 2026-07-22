"""Langfuse (v4) observability for MarketPulse runs.

Verified against the installed langfuse==4.14.1 (OTel-based) API:
  - `Langfuse()` reads LANGFUSE_PUBLIC_KEY / _SECRET_KEY / _HOST from env and
    registers the OTel tracer provider (do this once per process).
  - `langfuse.langchain.CallbackHandler(trace_context={"trace_id": ...})` binds
    the run's LLM/tool spans to a specific trace.
  - `create_trace_id(seed=thread_id)` gives a DETERMINISTIC trace id, so the
    initial stream and the post-HITL resume stream land in ONE trace per run.
  - The handler reads `langfuse_session_id` / `langfuse_tags` from the runnable
    config's `metadata`.
  - `get_trace_url(trace_id=...)` builds the console URL.

Everything degrades to a no-op when the keys are absent, so the app runs
identically without Langfuse configured (trace url is just None). Langfuse
exports over HTTP on a background thread — no psycopg / event-loop conflict, so
this works on native Windows too (unlike the Postgres audit writes).
"""

from __future__ import annotations

import asyncio
import os
from functools import lru_cache
from typing import Any

import structlog

log = structlog.get_logger(__name__)

TRACE_TAGS = ["marketpulse"]


def langfuse_enabled() -> bool:
    """True when both Langfuse keys are present in the environment."""
    return bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"))


@lru_cache(maxsize=1)
def _client() -> Any | None:
    """The process-wide Langfuse client, or None when unconfigured. Creating it
    registers the OTel tracer provider, so it must exist before any run."""
    if not langfuse_enabled():
        return None
    try:
        from langfuse import Langfuse

        # Reads LANGFUSE_PUBLIC_KEY / _SECRET_KEY / _HOST from env.
        return Langfuse()
    except Exception as exc:  # noqa: BLE001 — never let tracing setup break the app
        log.warning("langfuse_init_failed", error=str(exc))
        return None


def init_observability() -> bool:
    """Initialize tracing at startup. Returns True if Langfuse is active."""
    active = _client() is not None
    if active:
        log.info("langfuse_active", host=os.getenv("LANGFUSE_HOST", "cloud.langfuse.com"))
    else:
        log.info("langfuse_off", reason="LANGFUSE_PUBLIC_KEY / _SECRET_KEY not set")
    return active


def build_callback(thread_id: str) -> tuple[list[Any], dict[str, Any]]:
    """Return (callbacks, metadata) to merge into the graph's astream config.

    ([], {}) when Langfuse is off. The callback binds this run's spans to a
    deterministic trace (seeded by thread_id) and tags the trace with the
    thread_id as the Langfuse session, so a UI run maps to one trace.
    """
    lf = _client()
    if lf is None:
        return [], {}
    try:
        from langfuse.langchain import CallbackHandler

        trace_id = lf.create_trace_id(seed=thread_id)
        handler = CallbackHandler(trace_context={"trace_id": trace_id})
        metadata = {
            "langfuse_session_id": thread_id,
            "langfuse_tags": TRACE_TAGS,
        }
        return [handler], metadata
    except Exception as exc:  # noqa: BLE001
        log.warning("langfuse_callback_failed", error=str(exc))
        return [], {}


async def trace_url_for(thread_id: str) -> str | None:
    """The Langfuse trace URL for a run (deterministic by thread_id), or None.

    `get_trace_url` makes a (cached) API call, so it runs off the event loop.
    """
    lf = _client()
    if lf is None:
        return None
    try:
        trace_id = lf.create_trace_id(seed=thread_id)
        return await asyncio.to_thread(lf.get_trace_url, trace_id=trace_id)
    except Exception as exc:  # noqa: BLE001
        log.warning("langfuse_trace_url_failed", error=str(exc))
        return None


def shutdown() -> None:
    """Flush pending spans on process shutdown (best-effort)."""
    lf = _client()
    if lf is None:
        return
    try:
        lf.flush()
    except Exception as exc:  # noqa: BLE001
        log.warning("langfuse_flush_failed", error=str(exc))
