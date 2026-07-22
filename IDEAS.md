# IDEAS — parking lot

Scope guard for the streaming-console upgrade. Per the build brief: do **not**
start adjacent "nice ideas" mid-build. Log them here and keep going. Two kinds
of entries:

1. **Out of scope** — genuinely separate ideas, not part of this upgrade.
2. **Deferred within-scope** — real work this upgrade needs, scheduled for a
   specific later phase (captured here so it isn't lost, not so it's done early).

---

## Deferred within-scope (scheduled)

- **HITL events not persisted to the audit log.** `hitl_node`
  ([agent/graph.py](agent/graph.py)) calls `interrupt()` but never writes
  `hitl_request` / `hitl_response` events, though the schema
  ([db/schema/003_audit_log.sql](db/schema/003_audit_log.sql)) and
  `get_run_metadata` expect them. **Phase 3** DoD requires the human decision to
  land in the audit log, so add the two `write_event` calls there.
- **`supervisor_decision` and `tool_call` audit events also unwritten.** Only
  `sub_agent_end` + `synthesis` are logged today. Not required by any DoD, but
  the Langfuse trace (Phase 4) covers the same ground; revisit only if the audit
  log needs parity with the trace.
- **Langfuse v4 integration path unverified.** Installed `langfuse==4.14.1`
  (v4, OTel-based — newer than the v3 the brief assumed). Confirm the
  LangChain callback import + trace-URL API against the installed version in
  **Phase 4** before wiring it.
- **Real token streaming for the memo.** Phase 2 ships server-side re-chunking
  of the completed structured `Memo` (clean, no agent-core change). A later
  upgrade could stream the synthesis LLM's actual tokens via `astream_events`
  if a more authentic live feel is wanted.

### Phase 1 notes (streaming backend)

- **Live per-tool streaming (deliberate Phase 1 tradeoff).** The SSE layer
  drives the graph with `astream(stream_mode="updates")`, so a sub-agent's
  `tool.called`/`tool.result` events arrive together when its node completes,
  not live as each tool runs. Fine for single-round sub-agents; upgrade to
  `astream_events` (`on_tool_start`/`on_tool_end`) later if per-tool timing is
  wanted. See [backend/graph_runtime.py](backend/graph_runtime.py).
- **Resume "edit" semantics (Phase 3).** `POST /resume` accepts
  `{decision, editedContent}`; Phase 1 maps `editedContent` -> the graph's
  `retry_hint` and supports approve/reject/retry. Phase 3 adds a true "edit the
  low-confidence output" action reflected in the memo + audit log — which also
  reconciles the UI's Approve/Reject/**Edit** model with the graph's
  approve/reject/**retry** model.
- **In-process run registry (multi-worker limit).** `backend/runs.py` keeps run
  metadata (query, status, parked interrupt event) in `app.state.runs`. The
  graph *state* is durable in Postgres via the checkpointer, but this registry
  is per-process — a multi-worker backend would need it in Postgres too. Out of
  scope for the single-backend docker-compose finish line.
- **Native-Windows event-loop conflict → MemorySaver fallback (verified).**
  `AsyncPostgresSaver` (async psycopg) requires the `SelectorEventLoop`; the
  agent's MCP servers are stdio subprocesses and `anyio.open_process` requires
  the `ProactorEventLoop`. The graph must run on Proactor for MCP, so on
  `sys.platform == "win32"` the backend uses an in-process `MemorySaver`
  (single-process interrupt/resume still works; audit_log/memo psycopg writes
  are best-effort and fail silently on Proactor — existing behavior). Durable
  Postgres checkpointing engages automatically on Linux (docker-compose finish
  line), where the default loop does both. Override with
  `MARKETPULSE_CHECKPOINTER=postgres|memory`. See
  [backend/main.py](backend/main.py) `_checkpointer_kind`.
  - *Upgrade path for durable Postgres on Windows too:* run the AsyncPostgresSaver
    on a dedicated Selector-loop background thread and forward the checkpointer's
    async calls to it via `run_coroutine_threadsafe`, while the graph + MCP run
    on the Proactor loop. Non-trivial (async-generator `alist`, cross-loop
    futures, serde) — only worth it if durable checkpointing on native Windows
    dev becomes a hard requirement. Empirically ruled out the cheaper routes:
    sync `PostgresSaver` + async `astream` raises `NotImplementedError`.

## Out of scope (do not build now)

- **docker-compose backend containerization wrinkle (Phase 5, needs a design
  decision, not a new idea).** The agent spawns MCP servers as subprocesses:
  yelp via `uv run python -m ...`, sec-edgar + fred via `docker run ... stdio`.
  A backend running *inside* a container must mount the Docker socket
  (docker-out-of-docker) and have `uv`/`docker` on PATH. Decide the approach at
  Phase 5; don't pre-solve it.
- **Per-run latency = MCP cold-start, not compute (perf, Phase 5-ish).** Each
  sub-agent invocation cold-starts its MCP server: yelp `uv run python -m …`
  (~20-25s incl. Haiku tool-selection) and fred/sec `docker run --rm …` (a fresh
  container, ~35s). A full run is ~1 min, dominated by this + Anthropic API
  round-trips — NOT local compute, so a GPU/faster box doesn't help. Real fix:
  run the MCP servers as persistent, long-lived services (HTTP or a kept-warm
  stdio session) instead of spawning one per call. Touches mcp_client.py + infra
  — defer to the Phase 5 docker-compose design. (All LLM calls are Anthropic
  API; the project does no local model inference.)

---

_Add new ideas below with a one-line rationale and the phase they'd belong to
(or "out of scope"). Keep building._
