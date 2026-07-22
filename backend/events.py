"""The MarketPulse SSE event contract — the single source of truth.

This module defines every event the streaming backend emits and the exact
payload shape of each. The React console consumes the same contract; its
TypeScript mirror lives in `frontend/src/types/events.ts` and MUST be kept in
lockstep with this file (this Python module is canonical).

Design notes:
- Field names are camelCase on purpose. They cross the wire to a TypeScript
  client, so `threadId`/`targetAgent`/`toolName` match the frontend's idioms
  directly and need no alias layer.
- Each event travels as a *named* SSE event: `event: <name>\\ndata: <json>`.
  Native `EventSource` dispatches these via `addEventListener(name, ...)`, so
  the event name is the discriminator (there is no `type` field in the payload).
- `hitl.interrupt`, `run.finished`, and `error` are TERMINAL: after emitting
  one, the generator ends the stream. The client closes its EventSource on
  these (EventSource would otherwise auto-reconnect).
"""

from __future__ import annotations

import json
from enum import Enum
from typing import Any

from pydantic import BaseModel


class EventType(str, Enum):
    """Canonical SSE event names. String-valued so `.value` is the wire name."""

    RUN_STARTED = "run.started"
    SUPERVISOR_ROUTING = "supervisor.routing"
    AGENT_STARTED = "agent.started"
    TOOL_CALLED = "tool.called"
    TOOL_RESULT = "tool.result"
    AGENT_CONFIDENCE = "agent.confidence"
    AGENT_FINISHED = "agent.finished"
    HITL_INTERRUPT = "hitl.interrupt"
    MEMO_TOKEN = "memo.token"
    RUN_FINISHED = "run.finished"
    ERROR = "error"


# Terminal events: the stream ends immediately after one of these is emitted.
TERMINAL_EVENTS: frozenset[EventType] = frozenset(
    {EventType.HITL_INTERRUPT, EventType.RUN_FINISHED, EventType.ERROR}
)


# Human-readable display names for the three sub-agents, surfaced in the UI.
AGENT_DISPLAY_NAMES: dict[str, str] = {
    "yelp": "Yelp Sentiment",
    "sec": "SEC EDGAR",
    "fred": "FRED Macro",
}


# --- Payload models (one per event) ---------------------------------------

class RunStarted(BaseModel):
    threadId: str
    query: str


class SupervisorRouting(BaseModel):
    decision: str          # the supervisor's target token: yelp|sec|fred|synthesize|done
    targetAgent: str       # same value, named for the frontend orchestration view
    reasoning: str


class AgentStarted(BaseModel):
    agentId: str           # yelp | sec | fred
    agentName: str


class ToolCalled(BaseModel):
    agentId: str
    toolName: str
    args: dict[str, Any]


class ToolResult(BaseModel):
    agentId: str
    toolName: str
    summary: str


class AgentConfidence(BaseModel):
    agentId: str
    score: float
    threshold: float
    passed: bool


class AgentFinished(BaseModel):
    agentId: str
    outputSummary: str


class HitlInterrupt(BaseModel):
    """Low-confidence pause. The graph surfaces the gathered data + the
    flagged agent(s); the frontend renders an approval card from this."""

    agentId: str                       # primary low-confidence agent
    score: float                       # its confidence score
    lowConfidenceOutput: dict[str, Any] | None  # that agent's gathered data slot
    # Additive-but-useful context (a superset of the base contract):
    agentName: str | None = None
    threshold: float | None = None
    reason: str | None = None
    lowConfidenceAgents: list[dict[str, Any]] = []


class MemoToken(BaseModel):
    text: str


class RunFinished(BaseModel):
    threadId: str
    langfuseTraceUrl: str | None = None  # populated in Phase 4


class ErrorEvent(BaseModel):
    message: str


def sse(event_type: EventType, payload: BaseModel | dict[str, Any]) -> dict[str, str]:
    """Format one contract event for `sse_starlette.EventSourceResponse`.

    Returns a dict with `event` (the wire name) and `data` (JSON string). The
    generator in graph_runtime yields these; EventSourceResponse serializes the
    SSE frame (`event: <name>` / `data: <json>`).
    """
    if isinstance(payload, BaseModel):
        data = payload.model_dump_json()
    else:
        data = json.dumps(payload, default=str)
    return {"event": event_type.value, "data": data}
