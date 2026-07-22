"""Phase 1 backend: deterministic end-to-end test of the streaming loop.

Drives the real FastAPI endpoints (POST /runs -> GET /stream -> POST /resume ->
GET /stream) with a FAKE compiled graph, so the full interrupt/resume event
sequence is validated with no Postgres, no LLM, and no MCP servers. This is the
curl-testable Phase 1 DoD, expressed as an automated test.

Run: uv run pytest tests/test_backend_stream.py -q
"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

import backend.graph_runtime as gr
from backend.main import app


# --- Fakes -----------------------------------------------------------------

class FakeInterrupt:
    """Mimics langgraph's Interrupt object (has a `.value`)."""

    def __init__(self, value: dict) -> None:
        self.value = value


class FakeGraph:
    """Yields a pre-scripted list of update chunks per astream() call. Each
    GET /stream triggers exactly one astream() call, so successive streams
    (initial run, then resume) pop successive scripts."""

    def __init__(self, scripts: list[list[dict]]) -> None:
        self._scripts = [list(s) for s in scripts]
        self._i = 0

    def astream(self, _input, config=None, stream_mode=None, **_kw):
        chunks = self._scripts[self._i]
        self._i += 1

        async def gen():
            for chunk in chunks:
                yield chunk

        return gen()


MEMO = {
    "executive_summary": (
        "Chipotle shows steady fundamentals with revenue growth in its latest "
        "filing, though this memo draws on SEC data only and applies no macro "
        "or consumer-sentiment context."
    ),
    "findings": [
        {
            "headline": "Revenue grew in the most recent filing.",
            "detail": "CMG reported higher revenue and net income versus the prior period.",
            "citation": "sec:get_financials",
        }
    ],
    "data_sources_used": ["sec"],
    "caveats": ["Analysis reflects the most recent SEC filing only."],
    "confidence_summary": "SEC confidence was moderate after a human approved the low-confidence step.",
}


def _initial_script() -> list[dict]:
    return [
        {"supervisor": {"target_agent": "sec", "supervisor_log": ["Route to SEC for Chipotle filings."]}},
        {
            "sec_agent": {
                "sec_data": {
                    "results": [{"tool": "get_financials", "args": {"identifier": "CMG"}, "result": {"revenue": 1000}}],
                    "n_calls": 1,
                    "confidence": 0.45,
                    "confidence_reason": "Only partial financials retrieved.",
                    "data_quality_flags": ["partial_match"],
                },
                "tool_calls_made": [
                    {"agent": "sec", "tool": "get_financials", "input": {"identifier": "CMG"}, "output_preview": "{'revenue': 1000}"}
                ],
                "errors": [],
            }
        },
        {
            "__interrupt__": (
                FakeInterrupt(
                    {
                        "query": "How is Chipotle doing?",
                        "low_confidence_agents": [{"agent": "sec", "confidence": 0.45, "reason": "Only partial financials retrieved."}],
                        "data_gathered": {"sec": {"n_calls": 1, "confidence": 0.45}},
                    }
                ),
            )
        },
    ]


def _resume_script() -> list[dict]:
    return [
        {"hitl": {"hitl_decision": "approve", "hitl_pending": False}},
        {"supervisor": {"target_agent": "synthesize", "supervisor_log": ["Enough data; synthesize."]}},
        {"synthesize": {"final_memo": json.dumps(MEMO), "target_agent": "done"}},
    ]


def _parse_sse(text: str) -> list[tuple[str, dict]]:
    """Parse an SSE body into [(event_name, data_dict), ...], skipping pings."""
    events: list[tuple[str, dict]] = []
    name: str | None = None
    data_lines: list[str] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        if raw == "":
            if name is not None:
                blob = "\n".join(data_lines)
                try:
                    payload = json.loads(blob) if blob else {}
                except json.JSONDecodeError:
                    payload = {"_raw": blob}
                events.append((name, payload))
            name, data_lines = None, []
            continue
        if raw.startswith(":"):  # comment / ping
            continue
        if raw.startswith("event:"):
            name = raw[len("event:"):].strip()
        elif raw.startswith("data:"):
            data_lines.append(raw[len("data:"):].strip())
    return events


# --- Tests -----------------------------------------------------------------

def test_full_hitl_roundtrip_over_http(monkeypatch):
    monkeypatch.setattr(gr, "MEMO_TOKEN_DELAY", 0)

    # Inject fakes in place of the lifespan-built graph/registry (no DB needed).
    app.state.runs = {}
    app.state.graph = FakeGraph([_initial_script(), _resume_script()])
    client = TestClient(app)

    # 1. Create the run — no execution yet.
    created = client.post("/runs", json={"query": "How is Chipotle doing?"})
    assert created.status_code == 200
    thread_id = created.json()["threadId"]

    # 2. First stream: runs until the low-confidence HITL interrupt.
    stream1 = client.get(f"/runs/{thread_id}/stream")
    assert stream1.status_code == 200
    events1 = _parse_sse(stream1.text)
    names1 = [n for n, _ in events1]
    assert names1 == [
        "run.started",
        "supervisor.routing",
        "agent.started",
        "tool.called",
        "tool.result",
        "agent.confidence",
        "agent.finished",
        "hitl.interrupt",
    ], names1

    # Interrupt payload carries the flagged agent + its score.
    hitl = dict(events1)["hitl.interrupt"]
    assert hitl["agentId"] == "sec"
    assert hitl["score"] == 0.45
    assert hitl["threshold"] == 0.7
    # Confidence event correctly marks the failure.
    conf = dict(events1)["agent.confidence"]
    assert conf["passed"] is False and conf["score"] == 0.45

    # 3. Run is parked awaiting a decision.
    assert client.get(f"/runs/{thread_id}").json()["status"] == "interrupted"

    # 4. Human approves.
    resumed = client.post(f"/runs/{thread_id}/resume", json={"decision": "approve"})
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "resuming"

    # 5. Second stream: continuation through synthesis to the finished memo.
    stream2 = client.get(f"/runs/{thread_id}/stream")
    assert stream2.status_code == 200
    events2 = _parse_sse(stream2.text)
    names2 = [n for n, _ in events2]

    assert names2[0] == "supervisor.routing"   # routed to synthesize
    assert "agent.started" not in names2        # synthesize is not a sub-agent
    assert "memo.token" in names2
    assert names2[-1] == "run.finished"

    # The streamed memo tokens reconstruct the rendered memo exactly.
    tokens = [d["text"] for n, d in events2 if n == "memo.token"]
    assert "".join(tokens) == gr.memo_to_text(MEMO)

    # 6. Terminal state.
    assert client.get(f"/runs/{thread_id}").json()["status"] == "finished"


def test_reject_finishes_without_memo(monkeypatch):
    monkeypatch.setattr(gr, "MEMO_TOKEN_DELAY", 0)

    reject_resume = [
        {"hitl": {"hitl_decision": "reject", "hitl_pending": False}},
        # graph routes hitl -> END on reject: no synthesize, no memo.
    ]
    app.state.runs = {}
    app.state.graph = FakeGraph([_initial_script(), reject_resume])
    client = TestClient(app)

    thread_id = client.post("/runs", json={"query": "q"}).json()["threadId"]
    client.get(f"/runs/{thread_id}/stream")  # -> interrupt
    client.post(f"/runs/{thread_id}/resume", json={"decision": "reject"})
    events = _parse_sse(client.get(f"/runs/{thread_id}/stream").text)
    names = [n for n, _ in events]

    assert "memo.token" not in names
    assert names[-1] == "run.finished"
    assert client.get(f"/runs/{thread_id}").json()["status"] == "finished"


def test_resume_before_interrupt_is_conflict():
    app.state.runs = {}
    app.state.graph = FakeGraph([_initial_script()])
    client = TestClient(app)
    thread_id = client.post("/runs", json={"query": "q"}).json()["threadId"]
    # Resuming a run that hasn't been streamed/parked yet is a 409.
    r = client.post(f"/runs/{thread_id}/resume", json={"decision": "approve"})
    assert r.status_code == 409


def test_map_interrupt_and_memo_chunks_are_lossless():
    payload = {
        "low_confidence_agents": [{"agent": "fred", "confidence": 0.3, "reason": "no trend window"}],
        "data_gathered": {"fred": {"n_calls": 1}},
    }
    hitl = gr.map_interrupt_payload(payload)
    assert hitl.agentId == "fred" and hitl.score == 0.3
    assert hitl.agentName == "FRED Macro"

    text = gr.memo_to_text(MEMO)
    assert "".join(gr.chunk_memo_text(text)) == text
