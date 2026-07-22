# MarketPulse Console (React + TS + Tailwind v4)

The streaming console for MarketPulse — it consumes the backend's SSE event
contract ([`src/types/events.ts`](src/types/events.ts), mirror of
`backend/events.py`) over a native `EventSource` and renders a run live.

Design: the "Signal in the noise" / Evaluation-Harness system — Black Arrows
palette, mono telemetry + sans prose, confidence shown as PASS/FAIL verdicts
against the 0.7 threshold, subtle motion.

## Run (local dev)

Needs the backend running first:

```bash
# terminal 1 — backend (repo root)
uv run uvicorn backend.main:app --port 8000

# terminal 2 — console (this folder)
npm install       # first time only
npm run dev       # http://localhost:5173
```

Vite proxies `/runs` and `/health` to `http://127.0.0.1:8000`, so the browser's
`EventSource` hits the API same-origin (no CORS).

Try the **"Philadelphia coffee + macro"** example chip — it routes to two
sub-agents, passes confidence, and streams a memo (a clean non-HITL run). The
**"Vague query"** chip triggers HITL (the interactive approval card lands in
Phase 3; for now the console shows an "awaiting review" banner).

## What it renders

- **Orchestration** — supervisor + 3 sub-agent nodes; light up as
  `agent.started`/`agent.finished` arrive, with a PASS/FAIL confidence badge.
- **Tool feed** — `tool.called`/`tool.result` as a live observation log, grouped
  by agent.
- **Memo** — `memo.token`s appended as they stream.

## Layout

```
src/
  types/events.ts       contract mirror (canonical: backend/events.py)
  lib/api.ts            createRun / resumeRun / streamUrl
  hooks/useRun.ts       EventSource + reducer state machine
  components/           QueryBar, Orchestration, ToolFeed, MemoPanel, StatusPill
  App.tsx               layout
  index.css             Tailwind v4 @theme (Black Arrows tokens) + motion
```
