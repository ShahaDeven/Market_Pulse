"""Graph execution + SSE event mapping for the streaming backend.

Two responsibilities, kept separate so the mapping is testable without a graph:

1. **Pure mappers** — turn LangGraph `astream(stream_mode="updates")` node
   deltas into typed contract events (`backend/events.py`). No I/O, no agent
   imports, so they unit-test with canned dicts.

2. **`run_stream`** — drive the compiled graph, translate each delta, and handle
   the interrupt/resume loop: on `__interrupt__` it emits `hitl.interrupt`,
   records the checkpointed pause, and ends the generator cleanly so the SSE
   stream closes with state durably parked in Postgres.

Why `stream_mode="updates"` (not `astream_events`): the sub-agents run their
tools *inside* one graph node (single-round), so node-delta granularity gives us
every contract event — tool calls included, via the node's `tool_calls_made` —
without the fragility of matching `astream_events` names across langgraph
versions. The trade-off: a sub-agent's tool events arrive together when its node
completes, not live mid-node. Logged in IDEAS.md as an optional upgrade.

This module imports NO agent code at import time (build_graph is lazy-loaded)
so it stays free of the agent's env/LLM/DB import-time side effects.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from enum import Enum
from typing import Any, AsyncIterator, Protocol

from .events import (
    AGENT_DISPLAY_NAMES,
    AgentConfidence,
    AgentFinished,
    AgentStarted,
    ErrorEvent,
    EventType,
    HitlInterrupt,
    MemoToken,
    RunFinished,
    RunStarted,
    SupervisorRouting,
    ToolCalled,
    ToolResult,
    sse,
)

# Local mirror of agent.graph.HITL_CONFIDENCE_THRESHOLD. Kept local (like
# synthesize._LOW_CONFIDENCE_THRESHOLD) so this mapping layer imports no agent
# code and needs no env to load. If the agent threshold changes, change here too.
HITL_THRESHOLD: float = 0.7

# Sub-agent node name -> short agent id / data-slot key.
NODE_TO_AGENT: dict[str, str] = {
    "yelp_agent": "yelp",
    "sec_agent": "sec",
    "fred_agent": "fred",
}
SUB_AGENTS: frozenset[str] = frozenset(NODE_TO_AGENT.values())

# Per-token pacing for the streamed memo (seconds). Small enough to be
# negligible for curl, large enough to read as "streaming" in the console.
# Override with MEMO_TOKEN_DELAY_S=0 to disable.
MEMO_TOKEN_DELAY: float = float(os.getenv("MEMO_TOKEN_DELAY_S", "0.02"))

# Cap tool-result summaries so a chatty tool can't bloat an SSE frame.
_SUMMARY_MAX_CHARS = 600


class RunStatus(str, Enum):
    """Lifecycle of one run's thread. Shared with backend/runs.py."""

    CREATED = "created"        # POST /runs done; not yet executed
    RUNNING = "running"        # a stream is actively executing the graph
    INTERRUPTED = "interrupted"  # paused at HITL, awaiting POST /resume
    RESUMING = "resuming"      # resume queued; client will re-open the stream
    FINISHED = "finished"      # graph reached END
    ERROR = "error"            # graph raised


class StreamRecord(Protocol):
    """Minimal shape `run_stream` mutates. backend.runs.RunRecord satisfies it
    structurally (no import needed, so no circular dependency)."""

    status: RunStatus
    interrupt_event: dict[str, str] | None


def _truncate(value: Any, limit: int = _SUMMARY_MAX_CHARS) -> str:
    text = value if isinstance(value, str) else str(value)
    return text if len(text) <= limit else text[:limit] + "…"


# --- Pure mappers ----------------------------------------------------------

def map_supervisor_update(update: dict[str, Any]) -> list[dict[str, str]]:
    """supervisor delta -> supervisor.routing (+ agent.started if it routed to
    a sub-agent)."""
    target = update.get("target_agent") or ""
    log = update.get("supervisor_log") or []
    reasoning = log[-1] if log else ""

    events = [
        sse(
            EventType.SUPERVISOR_ROUTING,
            SupervisorRouting(decision=target, targetAgent=target, reasoning=reasoning),
        )
    ]
    if target in SUB_AGENTS:
        events.append(
            sse(
                EventType.AGENT_STARTED,
                AgentStarted(agentId=target, agentName=AGENT_DISPLAY_NAMES.get(target, target)),
            )
        )
    return events


def map_sub_agent_update(node: str, update: dict[str, Any]) -> list[dict[str, str]]:
    """sub-agent delta -> tool.called/tool.result per tool, then
    agent.confidence (when scored) and agent.finished."""
    agent = NODE_TO_AGENT[node]
    data = update.get(f"{agent}_data") or {}
    tool_calls = update.get("tool_calls_made") or []

    events: list[dict[str, str]] = []
    for call in tool_calls:
        tool_name = call.get("tool", "?")
        agent_id = call.get("agent", agent)
        events.append(
            sse(
                EventType.TOOL_CALLED,
                ToolCalled(agentId=agent_id, toolName=tool_name, args=call.get("input") or {}),
            )
        )
        events.append(
            sse(
                EventType.TOOL_RESULT,
                ToolResult(
                    agentId=agent_id,
                    toolName=tool_name,
                    summary=_truncate(call.get("output_preview", "")),
                ),
            )
        )

    confidence = data.get("confidence")
    if confidence is not None:
        events.append(
            sse(
                EventType.AGENT_CONFIDENCE,
                AgentConfidence(
                    agentId=agent,
                    score=confidence,
                    threshold=HITL_THRESHOLD,
                    passed=confidence >= HITL_THRESHOLD,
                ),
            )
        )

    events.append(
        sse(EventType.AGENT_FINISHED, AgentFinished(agentId=agent, outputSummary=_agent_summary(data)))
    )
    return events


def _agent_summary(data: dict[str, Any]) -> str:
    if data.get("error"):
        return f"error: {_truncate(data['error'], 200)}"
    n_calls = data.get("n_calls")
    if n_calls is None:
        n_calls = len(data.get("results") or [])
    parts = [f"{n_calls} tool call(s)"]
    conf = data.get("confidence")
    if conf is not None:
        parts.append(f"confidence {conf:.2f}")
    flags = data.get("data_quality_flags") or []
    if flags:
        parts.append(f"flags: {', '.join(flags)}")
    return ", ".join(parts)


def map_node_update(node: str, update: dict[str, Any]) -> list[dict[str, str]]:
    """Dispatch a single node delta to its contract events. Nodes with no
    surfaced event (check_confidence, hitl continuation) return []. `synthesize`
    is handled separately (memo token streaming) in run_stream."""
    if node == "supervisor":
        return map_supervisor_update(update)
    if node in NODE_TO_AGENT:
        return map_sub_agent_update(node, update)
    return []


def map_interrupt_payload(payload: dict[str, Any]) -> HitlInterrupt:
    """Graph interrupt payload -> hitl.interrupt event model."""
    low_conf = payload.get("low_confidence_agents") or []
    primary = low_conf[0] if low_conf else {}
    agent_id = primary.get("agent", "")
    data_gathered = payload.get("data_gathered") or {}
    return HitlInterrupt(
        agentId=agent_id,
        score=float(primary.get("confidence", 0.0)),
        lowConfidenceOutput=data_gathered.get(agent_id),
        agentName=AGENT_DISPLAY_NAMES.get(agent_id),
        threshold=HITL_THRESHOLD,
        reason=primary.get("reason"),
        lowConfidenceAgents=low_conf,
    )


def memo_to_text(memo: dict[str, Any]) -> str:
    """Render a structured Memo (already synthesized + validated) into the
    readable text the console streams token-by-token."""
    lines: list[str] = [memo.get("executive_summary", ""), ""]

    findings = memo.get("findings") or []
    if findings:
        lines.append("Key findings:")
        for i, finding in enumerate(findings, 1):
            lines.append(f"{i}. {finding.get('headline', '')}")
            detail = finding.get("detail")
            if detail:
                lines.append(f"   {detail}")
            citation = finding.get("citation")
            if citation:
                lines.append(f"   [{citation}]")

    caveats = memo.get("caveats") or []
    if caveats:
        lines.append("")
        lines.append("Caveats:")
        lines.extend(f"- {c}" for c in caveats)

    confidence_summary = memo.get("confidence_summary")
    if confidence_summary:
        lines.append("")
        lines.append(f"Confidence: {confidence_summary}")

    return "\n".join(lines)


def chunk_memo_text(text: str) -> list[str]:
    """Split memo text into word-ish tokens whose concatenation reconstructs the
    original exactly (each chunk carries its trailing whitespace)."""
    if not text:
        return []
    return re.findall(r"\s*\S+\s*", text)


# --- Streaming driver ------------------------------------------------------

async def _stream_memo(update: dict[str, Any]) -> AsyncIterator[dict[str, str]]:
    """Yield memo.token events for a synthesize delta (server-side re-chunk of
    the completed structured memo — the Phase 1 decision)."""
    raw = update.get("final_memo")
    if not raw:
        return
    try:
        memo = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        yield sse(EventType.MEMO_TOKEN, MemoToken(text=str(raw)))
        return
    for token in chunk_memo_text(memo_to_text(memo)):
        yield sse(EventType.MEMO_TOKEN, MemoToken(text=token))
        if MEMO_TOKEN_DELAY:
            await asyncio.sleep(MEMO_TOKEN_DELAY)


async def run_stream(
    graph: Any,
    thread_id: str,
    initial_input: Any,
    record: StreamRecord,
    *,
    emit_run_started: bool,
    query: str | None = None,
    extra_config: dict[str, Any] | None = None,
    trace_url: str | None = None,
) -> AsyncIterator[dict[str, str]]:
    """Execute (or resume) the graph, yielding SSE contract events.

    On `__interrupt__`: emit hitl.interrupt, stash it on the record, mark the
    run INTERRUPTED, and return — the SSE stream closes with state checkpointed.
    On normal completion: emit run.finished (with the Langfuse trace URL) and
    mark FINISHED. On failure: emit an error event and mark ERROR.

    `extra_config` (callbacks + metadata, e.g. the Langfuse handler) is merged
    into the astream config; `trace_url` is surfaced in run.finished.
    """
    config: dict[str, Any] = {"configurable": {"thread_id": thread_id}}
    if extra_config:
        config.update(extra_config)

    if emit_run_started:
        yield sse(EventType.RUN_STARTED, RunStarted(threadId=thread_id, query=query or ""))

    try:
        async for chunk in graph.astream(initial_input, config=config, stream_mode="updates"):
            if "__interrupt__" in chunk:
                interrupt_obj = chunk["__interrupt__"][0]
                payload = getattr(interrupt_obj, "value", interrupt_obj)
                event = sse(EventType.HITL_INTERRUPT, map_interrupt_payload(payload))
                record.status = RunStatus.INTERRUPTED
                record.interrupt_event = event
                yield event
                return  # end the stream; graph state is durably parked

            for node, update in chunk.items():
                if not isinstance(update, dict):
                    continue
                if node == "synthesize":
                    async for memo_event in _stream_memo(update):
                        yield memo_event
                    continue
                for event in map_node_update(node, update):
                    yield event

        record.status = RunStatus.FINISHED
        yield sse(EventType.RUN_FINISHED, RunFinished(threadId=thread_id, langfuseTraceUrl=trace_url))

    except Exception as exc:  # noqa: BLE001 — surface any run failure to the client
        record.status = RunStatus.ERROR
        yield sse(EventType.ERROR, ErrorEvent(message=f"{type(exc).__name__}: {exc}"))


def build_runtime_graph(checkpointer: Any) -> Any:
    """Compile the agent graph with a durable checkpointer for the API.

    Lazy-imports build_graph so this module stays import-light (the agent
    package validates env vars and constructs LLM clients at import time).
    """
    from agent.graph import build_graph

    return build_graph(checkpointer=checkpointer)
