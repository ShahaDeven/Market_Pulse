# CLAUDE.md — MarketPulse Project Context

## Project goal
Build a multi-source equity-research agent that drafts company-outlook memos
from SEC filings (EDGAR), macro indicators (FRED), and consumer-sentiment
signals (Yelp Open Dataset), with confidence-gated HITL approval before
publication. A React console streams each run live over SSE.

## Commands
```bash
uv sync                                          # install
docker compose up -d --build                     # Postgres + backend + console
uv run python scripts/load_yelp_data.py          # load Yelp data (once, ~10 min)

# Console with hot reload
docker compose up -d postgres
uv run uvicorn backend.main:app --port 8000      # terminal 1: API
cd frontend && npm install && npm run dev        # terminal 2: http://localhost:5173
cd frontend && npm run build && npm run lint     # type-check + build, oxlint

uv run python -m agent.cli "your question"       # one-off query, no UI
uv run pytest                                    # Yelp tool tests skip without Postgres
uv run pytest tests/test_backend_stream.py -q    # fake graph: no Postgres, LLM or MCP
uv run python -m evals.runner                    # run all goldens (paid API calls)
uv run python -m evals.scorer                    # score the latest results (paid)
```
Ports: console 5173, API 8000, Postgres 5433 on the host (5432 inside Docker).
Env vars are documented in `.env.example`; Langfuse keys are optional.

## Stack (decided — do not propose alternatives)
- Python 3.11+
- Agent framework: LangGraph (locked at 1.2.9) (NOT LangChain AgentExecutor — it's deprecated)
- MCP framework: FastMCP for our custom server
- LLMs: Claude Sonnet 4.5 (supervisor, synthesis, eval scorer), Claude Haiku 4.5
  (sub-agents, confidence judge). No OpenAI model is used, though
  `langchain-openai` is still a dependency
- State store: PostgreSQL 18 in Docker
- API: FastAPI + sse-starlette
- Console: React 19 + TypeScript + Vite + Tailwind v4, native `EventSource`
- Tracing: Langfuse (does nothing when its keys are unset)
- Fallback UI: Streamlit (`reviewer_ui/`), superseded by the console
- Validation: Pydantic v2
- Package manager: uv (NOT pip directly, NOT poetry)
- Containerization: Docker + Docker Compose
- Testing: pytest

## Build-vs-buy decisions (locked)
- `sec-edgar-mcp` — using stefanoamorelli/sec-edgar-mcp v1.0.8 (community, AGPL-3.0)
- `fred-mcp-server` — using stefanoamorelli/fred-mcp-server (community, AGPL-3.0). Decided on
  v1.0.2, but `docker-compose.yml` and `agent/mcp_client.py` still run `:latest`
- `yelp-events-mcp` — our own, 3 tools (no community server exists)

## Folder structure
ARCHITECTURE.md has the design decisions (ADRs), but predates the console and the
current evals; where it disagrees with the README or the code, trust those. Top level:
- agent/ — LangGraph orchestration: `supervisor.py`, `sub_agents/`, `confidence.py`,
  `synthesize.py`, wired together in `graph.py`
- backend/ — FastAPI: `runs.py` (endpoints), `graph_runtime.py` (graph → SSE events),
  `events.py` (event contract), `observability.py` (Langfuse)
- frontend/ — React console; `hooks/useRun.ts` drives a run
- mcp_servers/yelp_events_mcp/ — our custom MCP server
- mcp_servers/third_party/ — config for community servers (not source)
- reviewer_ui/ — Streamlit app (fallback)
- db/schema/ — numbered SQL migration files
- scripts/ — one-off data loaders
- evals/ — `golden_memos/` (6 YAML goldens), `runner.py`, `scorer.py`
- tests/ — backend stream tests
- docker/ — Dockerfiles + nginx config
- docker-compose.yml — service orchestration at root
- IDEAS.md — parking lot for deferred work

## How a run works
- `POST /runs` creates a thread without executing it; `GET /runs/{threadId}/stream` runs
  the graph; `POST /runs/{threadId}/resume` queues approve/reject/retry, and the client
  then re-opens the stream. They are split because `EventSource` can't send a body.
- Confidence below 0.7 calls LangGraph `interrupt()`. `hitl.interrupt`, `run.finished`
  and `error` each end the stream.
- Langfuse shows the paused segment as an errored span. That is the HITL pause, not a bug.

## Gotchas
- The SSE contract lives in `backend/events.py` and is mirrored by hand in
  `frontend/src/types/events.ts`. Change both together.
- The 0.7 threshold is hard-coded in `agent/graph.py`, `agent/synthesize.py` and
  `backend/graph_runtime.py`. Change all three. `CONFIDENCE_THRESHOLD` in `.env` is not read.
- On native Windows the backend uses an in-memory checkpointer, so paused runs are lost on
  restart: async psycopg and the MCP subprocesses need different event loops. In Docker it
  uses durable `AsyncPostgresSaver`. `MARKETPULSE_CHECKPOINTER=postgres|memory` overrides.
- `db/schema/` files run only when the Postgres volume is first created. Apply later
  migrations by hand.
- SEC and FRED queries need Docker running: the agent starts those MCP servers with
  `docker run`, which is why the backend container mounts the Docker socket.
- Each sub-agent call cold-starts its MCP server, and that dominates run time.

## Conventions
- Type hints required on all function signatures
- Pydantic models for all data crossing boundaries (MCP tool I/O, agent state)
- Logging via structlog with JSON output (never print())
- Prompts live as .md files in agent/prompts/, loaded at runtime — NOT as Python strings.
  Not done yet: every prompt is still a Python string in its module and `agent/prompts/` is
  empty. Put new prompts there; ask before moving the existing ones
- All SQL in db/schema/ files, never inline in Python (except simple queries in tools)
- One MCP tool per file once a server exceeds 5 tools; below that, group in tools.py — keep them isolated and testable
- Tests live next to code: mcp_servers/yelp_events_mcp/tests/. Backend tests are in tests/

## Things to NOT do
- Don't use LangChain AgentExecutor (deprecated). Use LangGraph.
- Don't write prompts as multi-line Python strings. Use .md files.
- Don't put secrets in .env that's committed. Use .env.example for documentation.
- Don't create new files without checking ARCHITECTURE.md for the right location.
- Don't suggest alternative libraries when a decision is in this file.
- Don't write more than ~100 lines without stopping for human review.
- Don't generate or edit eval data. The goldens in evals/golden_memos/ are snapshots of real
  agent runs (evals/gold_memos/ is an empty leftover).

## Verification protocol
After every code change:
1. Show me the diff before applying.
2. Tell me what to run to verify (pytest command, manual test steps).
3. Wait for me to confirm before moving to the next task.