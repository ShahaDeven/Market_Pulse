# MarketPulse Backend (FastAPI)

Streaming API layer that drives the existing LangGraph agent and exposes it to
the React console over SSE. Lives alongside the agent — it does **not** replace
the Streamlit reviewer UI (kept as a documented fallback).

## Run (local dev)

```bash
# from the repo root
uv run uvicorn backend.main:app --reload --port 8000
```

Then:

```bash
curl http://127.0.0.1:8000/health
# {"status":"ok","service":"marketpulse-backend","version":"0.1.0"}
```

## Configuration

Reuses the project `.env` (same `DATABASE_URL`, `ANTHROPIC_API_KEY`,
`SEC_EDGAR_USER_AGENT`, `FRED_API_KEY` as the agent). API-only extras:

| Var | Default | Purpose |
|---|---|---|
| `API_HOST` | `127.0.0.1` | uvicorn bind host |
| `API_PORT` | `8000` | uvicorn bind port |
| `FRONTEND_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | CORS allow-list (CSV) for the Vite dev server |

## Endpoints (Phase 1)

| Method | Path | Body | Returns |
|---|---|---|---|
| `POST` | `/runs` | `{ "query": "..." }` | `{ "threadId": "..." }` — creates a thread; does **not** execute |
| `GET` | `/runs/{threadId}/stream` | — | `text/event-stream` (SSE) — executes/resumes the graph, emits typed events |
| `POST` | `/runs/{threadId}/resume` | `{ "decision": "approve\|reject\|retry", "editedContent"?: "..." }` | `{ "threadId", "status": "resuming" }` |
| `GET` | `/runs/{threadId}` | — | `{ "threadId", "status", "query" }` — status probe (aids curl testing) |

Start (POST) and stream (GET) are split because the browser's native
`EventSource` cannot send a request body.

### SSE event contract

Emitted as **named** SSE events (`event: <name>` / `data: <json>`). The single
source of truth is [`backend/events.py`](events.py); the TypeScript mirror is
`frontend/src/types/events.ts`.

`run.started` · `supervisor.routing` · `agent.started` · `tool.called` ·
`tool.result` · `agent.confidence` · `agent.finished` · `hitl.interrupt` ·
`memo.token` · `run.finished` · `error`

`hitl.interrupt`, `run.finished`, and `error` are **terminal** — the stream ends
after them; the client closes its `EventSource` (which would otherwise
auto-reconnect).

### Durable checkpointer

The lifespan handler opens an async psycopg pool, builds an `AsyncPostgresSaver`,
runs `.setup()` once, and compiles the agent graph against it — so a run
interrupted in one HTTP request is resumed in another. Needs Postgres reachable
on `DATABASE_URL` (host port `5433` by default).

## Driving a run with curl (end-to-end)

Prerequisites: Postgres up (`docker compose up -d postgres`), Docker running (for
the SEC/FRED MCP images), the Yelp dataset loaded, and `ANTHROPIC_API_KEY` set.

```bash
# 1. start the API
uv run uvicorn backend.main:app --port 8000

# 2. create a run. "Tell me about coffee shops" is the validated HITL trigger
#    (eval golden query_004): too vague to pick a city, so Yelp makes no tool
#    calls, scores 0.0 confidence, and trips the interrupt. (A geographic
#    mismatch like "...in Boston" instead routes straight to done — no HITL.)
curl -s -X POST localhost:8000/runs -H 'content-type: application/json' \
  -d '{"query":"Tell me about coffee shops"}'
# -> {"threadId":"<TID>"}

# 3. stream it — runs until the HITL interrupt, then the stream closes
curl -N localhost:8000/runs/<TID>/stream
# ... events ... ends with:  event: hitl.interrupt

# 4. approve (or reject / retry) the parked run
curl -s -X POST localhost:8000/runs/<TID>/resume \
  -H 'content-type: application/json' -d '{"decision":"approve"}'
# -> {"threadId":"<TID>","status":"resuming"}

# 5. re-open the stream to watch synthesis -> streamed memo -> run.finished
curl -N localhost:8000/runs/<TID>/stream
```

> The full event sequence (including the interrupt/resume loop) is covered by
> `tests/test_backend_stream.py`, which drives the real endpoints against a fake
> graph — no Postgres/LLM/MCP needed:
> `uv run pytest tests/test_backend_stream.py -q`.
