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

## Out of scope (do not build now)

- **docker-compose backend containerization wrinkle (Phase 5, needs a design
  decision, not a new idea).** The agent spawns MCP servers as subprocesses:
  yelp via `uv run python -m ...`, sec-edgar + fred via `docker run ... stdio`.
  A backend running *inside* a container must mount the Docker socket
  (docker-out-of-docker) and have `uv`/`docker` on PATH. Decide the approach at
  Phase 5; don't pre-solve it.

---

_Add new ideas below with a one-line rationale and the phase they'd belong to
(or "out of scope"). Keep building._
