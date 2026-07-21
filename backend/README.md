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

## Status

- **Phase 0 (done):** skeleton — `/health`, CORS, lifespan hook stub.
- **Phase 1 (next):** typed SSE event contract + `POST /runs`,
  `GET /runs/{threadId}/stream`, `POST /runs/{threadId}/resume`, backed by an
  `AsyncPostgresSaver` durable checkpointer initialized in the lifespan handler.
