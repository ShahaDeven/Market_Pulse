"""Run lifecycle endpoints: create -> stream -> (interrupt) -> resume -> stream.

Three endpoints, matching the Phase 1 contract:

  POST /runs                     {query}                 -> {threadId}   (no exec)
  GET  /runs/{threadId}/stream   SSE                     -> typed events
  POST /runs/{threadId}/resume   {decision, editedContent?} -> {status}

Start (POST) and stream (GET) are split because the browser uses native
`EventSource`, which cannot send a request body. The interrupt/resume loop:
the GET stream runs until the graph hits HITL, emits `hitl.interrupt`, and ends
with state parked in Postgres; POST /resume queues a `Command(resume=...)`; the
client re-opens GET /stream to watch the continuation.

Run metadata (query, status, the parked interrupt event) lives in an in-process
registry on `app.state.runs`. The graph *state* is durable in Postgres via the
checkpointer; this registry is per-process convenience. A multi-worker
deployment would move it into Postgres too — out of scope for the local /
single-backend docker-compose finish line (noted in IDEAS.md).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from . import observability as obs
from .events import EventType, RunFinished, sse
from .graph_runtime import RunStatus, run_stream

router = APIRouter(tags=["runs"])


@dataclass
class RunRecord:
    """Per-thread run metadata. Satisfies graph_runtime.StreamRecord."""

    threadId: str
    query: str
    status: RunStatus = RunStatus.CREATED
    interrupt_event: dict[str, str] | None = None
    resume_command: Any = field(default=None, repr=False)


# --- Request / response models --------------------------------------------

class CreateRunRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)


class CreateRunResponse(BaseModel):
    threadId: str


class ResumeRequest(BaseModel):
    decision: Literal["approve", "reject", "retry"]
    # For "retry", this is the hint fed to the supervisor/sub-agent. Phase 3 will
    # extend this into true content editing of the low-confidence output.
    editedContent: str | None = None


class ResumeResponse(BaseModel):
    threadId: str
    status: str


class RunStatusResponse(BaseModel):
    threadId: str
    status: str
    query: str


def _registry(request: Request) -> dict[str, RunRecord]:
    runs = getattr(request.app.state, "runs", None)
    if runs is None:  # lifespan not run (e.g. app misconfigured)
        raise HTTPException(status_code=503, detail="run registry not initialized")
    return runs


def _record_or_404(request: Request, thread_id: str) -> RunRecord:
    record = _registry(request).get(thread_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"unknown threadId: {thread_id}")
    return record


@router.post("/runs", response_model=CreateRunResponse)
async def create_run(body: CreateRunRequest, request: Request) -> CreateRunResponse:
    """Create a run + LangGraph thread_id. Does NOT execute the graph."""
    thread_id = uuid.uuid4().hex
    _registry(request)[thread_id] = RunRecord(threadId=thread_id, query=body.query)
    return CreateRunResponse(threadId=thread_id)


@router.get("/runs/{thread_id}")
async def run_status(thread_id: str, request: Request) -> RunStatusResponse:
    """Lightweight status probe (aids curl testing; not part of the SSE flow)."""
    record = _record_or_404(request, thread_id)
    return RunStatusResponse(threadId=thread_id, status=record.status.value, query=record.query)


@router.get("/runs/{thread_id}/stream")
async def stream_run(thread_id: str, request: Request) -> EventSourceResponse:
    """SSE: execute (or resume) the graph and emit typed contract events."""
    record = _record_or_404(request, thread_id)
    graph = request.app.state.graph

    if record.status == RunStatus.CREATED:
        from agent.state import new_state

        initial_input: Any = new_state(record.query)
        emit_started = True
        record.status = RunStatus.RUNNING

    elif record.status == RunStatus.RESUMING:
        initial_input = record.resume_command
        emit_started = False
        record.status = RunStatus.RUNNING

    elif record.status == RunStatus.INTERRUPTED:
        # Reconnect while parked (e.g. EventSource auto-reconnect): re-emit the
        # stored interrupt so the card re-renders, then end. Idempotent.
        parked = record.interrupt_event

        async def replay_interrupt():
            if parked is not None:
                yield parked

        return EventSourceResponse(replay_interrupt())

    elif record.status == RunStatus.RUNNING:
        raise HTTPException(status_code=409, detail="run is already streaming")

    else:  # FINISHED or ERROR: nothing to execute; send a terminal marker.
        finished_thread = thread_id
        finished_url = await obs.trace_url_for(thread_id)

        async def already_done():
            yield sse(EventType.RUN_FINISHED, RunFinished(threadId=finished_thread, langfuseTraceUrl=finished_url))

        return EventSourceResponse(already_done())

    # Attach the Langfuse handler (no-op when unconfigured) and resolve the run's
    # trace URL to surface in run.finished.
    callbacks, metadata = obs.build_callback(thread_id)
    extra_config = {"callbacks": callbacks, "metadata": metadata} if callbacks else None
    trace_url = await obs.trace_url_for(thread_id)

    generator = run_stream(
        graph,
        thread_id,
        initial_input,
        record,
        emit_run_started=emit_started,
        query=record.query,
        extra_config=extra_config,
        trace_url=trace_url,
    )
    return EventSourceResponse(generator)


@router.post("/runs/{thread_id}/resume", response_model=ResumeResponse)
async def resume_run(thread_id: str, body: ResumeRequest, request: Request) -> ResumeResponse:
    """Queue a resume decision for a parked run. The client then re-opens the
    stream to watch the continuation. Does not stream itself."""
    record = _record_or_404(request, thread_id)
    if record.status != RunStatus.INTERRUPTED:
        raise HTTPException(
            status_code=409,
            detail=f"run is not awaiting resume (status={record.status.value})",
        )

    from langgraph.types import Command

    # Map the API decision to the graph's HITL resume shape (see agent/graph.py
    # hitl_node: expects {"decision", "retry_hint"}).
    resume_payload = {"decision": body.decision, "retry_hint": body.editedContent or ""}
    record.resume_command = Command(resume=resume_payload)
    record.interrupt_event = None
    record.status = RunStatus.RESUMING

    return ResumeResponse(threadId=thread_id, status=RunStatus.RESUMING.value)
