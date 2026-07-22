# MarketPulse

MarketPulse is a multi-agent equity-research system that drafts company-outlook
memos by triangulating three evidence channels — SEC filings, macroeconomic
indicators, and consumer signals — through a LangGraph supervisor routing to
specialist sub-agents over 44 MCP tools. Each sub-agent's output passes through
an LLM-as-judge confidence gate; low-confidence memos pause via LangGraph
interrupts for human review in a live streaming console — a React/SSE UI that
shows the agents working in real time and lets a reviewer approve, edit, or
reject the low-confidence step mid-run. Every supervisor decision and
tool call lands in a SHA-256 hash-chained audit log. The system is evaluated by
a 6-golden semantic eval suite that scores faithfulness, citation correctness,
and confidence calibration; the current pass rate is 15–16 of 18 dimension
checks across runs.

## Architecture

```mermaid
flowchart TD
    %% ---------- Entry points ----------
    subgraph ENTRY["Entry Points"]
        CONSOLE["Streaming Console<br/>React + TS · live SSE"]
        API["FastAPI backend<br/>POST /runs · GET /stream · POST /resume"]
        CLI["CLI<br/>uv run python -m agent.cli"]
        UI["Streamlit UI<br/>(documented fallback)"]
    end

    %% ---------- Agent graph ----------
    subgraph GRAPH["Agent Graph — LangGraph supervisor"]
        direction TB
        SUP["supervisor<br/>(routes evidence channels)"]
        YA["yelp_agent"]
        SA["sec_agent"]
        FA["fred_agent"]
        CC{"check_confidence<br/>(5-axis rubric)"}
        HITL["hitl<br/>(pause if confidence &lt; 0.7)"]
        SYN["synthesize<br/>(draft memo)"]

        SUP -.-> YA
        SUP -.-> SA
        SUP -.-> FA
        YA --> CC
        SA --> CC
        FA --> CC
        CC -.->|low conf| HITL
        CC -.->|ok| SUP
        HITL -.-> SUP
        SUP -.-> SYN
    end

    %% ---------- MCP servers ----------
    subgraph MCP["MCP Servers"]
        YMCP["yelp-events<br/>FastMCP (local)"]
        SMCP["sec-edgar<br/>MCP — Docker · 21 tools"]
        FMCP["fred<br/>MCP — Docker · 20 tools"]
    end

    %% ---------- Persistence ----------
    subgraph PG["PostgreSQL 18 (Docker)"]
        YDATA["businesses · reviews · tips<br/>Yelp Open Dataset · 1.4M+ rows"]
        AUDIT["audit_log<br/>(append-only, hash-chained)"]
        MEMOS["memos<br/>(synthesized artifacts)"]
    end

    %% ---------- Edges across layers ----------
    CONSOLE <-->|"typed SSE events · resume"| API
    API -->|query| SUP
    API <-->|approve / edit / reject| HITL
    CLI -->|query| SUP
    UI <-->|approve / reject| HITL

    YA <--> YMCP
    SA <--> SMCP
    FA <--> FMCP
    YMCP --> YDATA

    GRAPH -.->|every decision,<br/>tool call, HITL event| AUDIT
    SYN -->|publish| MEMOS
    HITL -.->|END| STOP(["END"])
    SUP -.->|END| STOP
    SYN --> STOP

    UI -.->|read| MEMOS
    UI -.->|read| AUDIT

    classDef entry fill:#e8f0fe,stroke:#4285f4,color:#000
    classDef core fill:#f2f0ff,stroke:#7c4dff,color:#000
    classDef mcp fill:#fff4e5,stroke:#fb8c00,color:#000
    classDef pg fill:#e6f4ea,stroke:#34a853,color:#000

    class CLI,UI,CONSOLE,API entry
    class SUP,YA,SA,FA,CC,HITL,SYN core
    class YMCP,SMCP,FMCP mcp
    class YDATA,AUDIT,MEMOS pg
```

A user query enters via the streaming console (React → FastAPI), the CLI, or the
Streamlit fallback, and always starts at the supervisor. The supervisor decomposes the query and routes to one
specialist sub-agent at a time — `yelp_agent`, `sec_agent`, or `fred_agent` —
looping back through itself to pick the next channel. Each sub-agent selects
tools from its MCP server, executes the selected tool calls in parallel, and
returns findings to `check_confidence`. If a sub-agent's confidence falls below
0.7, `check_confidence` routes to the `hitl` node, which interrupts and pauses
the graph; the console surfaces the pause as an interactive approval card and
lets a human approve, reject (terminal), or edit — feeding their guidance back
into a re-run of the low-confidence step. Otherwise control returns to the supervisor.
Once the needed evidence is gathered, the supervisor routes to `synthesize`,
which produces the final memo and ends. Every supervisor decision, tool call,
and HITL event is appended to a SHA-256 hash-chained audit log; the synthesized
memo lands in a `memos` table for the reviewer UI to browse.

The standalone diagram lives at [docs/architecture.md](./docs/architecture.md).

## Streaming console

A FastAPI backend streams the agent graph over Server-Sent Events to a React +
TypeScript console, so a run is watchable as it happens instead of appearing all
at once when it finishes.

![MarketPulse console — live HITL approval card](docs/img/console-hitl.png)

**What it renders live**

- **Orchestration** — the supervisor node (with its live routing rationale) and
  the three sub-agent nodes, lighting up as `agent.started` / `agent.finished`
  arrive, each landing a PASS/FAIL confidence verdict against the 0.7 threshold.
- **Tool feed** — `tool.called` / `tool.result` as an observation log, per agent.
- **Memo** — the synthesized memo streamed in token by token.
- **Approval card** — on a low-confidence pause: Approve / Reject / **Edit**
  (your guidance re-runs the flagged step), then the stream continues to the
  finished memo.

### SSE event contract

One typed contract, defined once in [`backend/events.py`](backend/events.py) and
mirrored for the client in
[`frontend/src/types/events.ts`](frontend/src/types/events.ts).

| event | payload |
|---|---|
| `run.started` | `{ threadId, query }` |
| `supervisor.routing` | `{ decision, targetAgent, reasoning }` |
| `agent.started` | `{ agentId, agentName }` |
| `tool.called` | `{ agentId, toolName, args }` |
| `tool.result` | `{ agentId, toolName, summary }` |
| `agent.confidence` | `{ agentId, score, threshold, passed }` |
| `agent.finished` | `{ agentId, outputSummary }` |
| `hitl.interrupt` | `{ agentId, score, lowConfidenceOutput, … }` — stream ends; card appears |
| `memo.token` | `{ text }` |
| `run.finished` | `{ threadId, langfuseTraceUrl }` |
| `error` | `{ message }` |

`hitl.interrupt`, `run.finished`, and `error` are terminal — the stream closes
and the client stops reconnecting.

**The interrupt/resume loop.** `POST /runs` creates a LangGraph `thread_id`
without executing (the browser's native `EventSource` can't POST a body, so
start and stream are separate). `GET /runs/{threadId}/stream` runs the graph;
when it hits `interrupt()` the backend emits `hitl.interrupt` and ends the
stream with state checkpointed. `POST /runs/{threadId}/resume` continues the
same thread with `Command(resume=…)`, and the client re-opens the stream to
watch the rest. The whole loop is covered by
[`tests/test_backend_stream.py`](tests/test_backend_stream.py), which drives the
real endpoints against a fake graph (no Postgres/LLM/MCP needed).

### Observability

With `LANGFUSE_*` keys set, every run is traced: LLM calls, tool calls, latency,
and cost. The trace id is derived deterministically from the `threadId`, so the
initial stream and the post-HITL resume land in **one trace per run**, tagged
with the `threadId` as the Langfuse session. The trace URL rides in
`run.finished` and surfaces as a **"View trace →"** link in the console footer.
Without keys it's a graceful no-op (`trace · off`) and nothing else changes.

![Langfuse trace for a run](docs/img/langfuse-trace.png)

> **Reading the trace:** LangGraph implements `interrupt()` by *raising* a
> `GraphInterrupt` to suspend the graph, so the paused segment shows up in
> Langfuse as an **errored span with no output**. That's the HITL pause, not a
> failure — the run resumes and completes in the same trace.

## Key features

- **Supervisor-routed multi-agent architecture** — LangGraph state machine with 3 specialist sub-agents (Yelp, SEC EDGAR, FRED) over 44 MCP tools; the supervisor decomposes queries and routes each evidence channel to its sub-agent in turn, and each sub-agent fires its selected MCP tool calls in parallel.
- **Self-authored MCP server** — the yelp-events server (FastMCP + Postgres) exposes 3 temporal-analytics tools (review velocity over N-week windows, rating deltas between periods, category-scoped business discovery) over 1.4M+ Yelp reviews; it complements two community Dockerized MCP servers for SEC EDGAR and FRED.
- **Structured confidence gating with interactive HITL** — each sub-agent's output is scored 0–1 by an LLM judge (Claude Haiku 4.5, Pydantic-structured output with `score`, `reason`, `data_quality_flags`); scores below 0.7 trigger a LangGraph `interrupt()` that pauses the graph on a durable checkpoint. The console renders an approval card where a human approves, rejects, or edits — resuming the *same* checkpointed thread from a separate HTTP request.
- **Real-time streaming console** — one typed SSE event contract (11 events, defined once and mirrored client-side) streams supervisor routing, agent lifecycle, tool calls, confidence verdicts, and the memo token-by-token into a React/TS console; every run is traced end-to-end in Langfuse (cost, latency, LLM + tool spans) with the trace linked from the UI.
- **Hash-chained audit log** — every supervisor decision, tool invocation, and HITL event is appended to Postgres with SHA-256 chaining and advisory locks for concurrent safety; the log is queryable and tamper-evident.
- **Snapshot-based semantic eval** — 6 golden memos scored by an LLM judge across 3 dimensions (faithfulness, citation correctness, confidence calibration); goldens are actual agent-run snapshots (not idealized targets), and the semantic scorer matches meaning rather than literal values.
- **Honest handling of no-data paths** — when a sub-agent has no data to cite (out-of-scope dataset, missing city, empty tool result), synthesis emits a memo that surfaces the absence rather than fabricating; the eval suite includes goldens specifically for these paths, and the scoring artifacts they produce are treated as accepted behavior rather than regressions.

## Tech stack

**Agents & orchestration**
- LangGraph 1.2 (supervisor + sub-agents, state machine, interrupt-based HITL)
- Claude Sonnet 4.5 (supervisor, synthesis, scorer judge)
- Claude Haiku 4.5 (sub-agents, confidence judge)
- LangChain (structured output via Pydantic, MCP tool binding)

**MCP integration**
- 3 MCP servers, 44 total tools:
  - `yelp-events` — self-authored FastMCP server, 3 temporal-analytics tools (review velocity, rating delta, category search) over Postgres
  - `sec-edgar` — community MCP, 21 tools (Dockerized)
  - `fred` — community MCP, 20 tools (Dockerized)
- FastMCP for the self-authored server
- `langchain-mcp-adapters` for the client-side tool binding

**Streaming console**
- FastAPI 0.139 + `sse-starlette` — typed 11-event SSE contract, `POST /runs` /
  `GET /runs/{id}/stream` / `POST /runs/{id}/resume`
- React 19 + TypeScript 6 + Vite 8 + Tailwind v4, native `EventSource` client
- `AsyncPostgresSaver` (`langgraph-checkpoint-postgres` 3.1) — durable
  checkpoints so a HITL pause resumes from a separate HTTP request
- Langfuse 4.14 — per-run traces (LLM + tool spans, latency, cost), trace id
  seeded from the `threadId` so a run maps to exactly one trace

**Persistence**
- PostgreSQL 18 (Docker, host port 5433)
- psycopg 3 (async) for connection pooling
- LangGraph checkpoint tables (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`)
- 1.75M+ rows across businesses (150K), reviews (1.4M), tips (182K) from the Yelp Open Dataset
- `audit_log` table: append-only, SHA-256 hash-chained, Postgres advisory locks for concurrency
- `memos` table: synthesized artifacts, JSONB payload, indexed for the reviewer UI

**Reviewer UI (Streamlit — superseded by the console, kept as a fallback)**
- Streamlit (background thread + queue for agent execution, 3-second auto-refresh during active runs)
- Reads Postgres directly (memos + audit_log)
- Handles HITL via a UI→thread response queue

**Evaluation**
- 6 golden memos (YAML), 3 semantic scoring dimensions
- LLM-as-judge scorer (Claude Sonnet 4.5, temperature=0, structured verdict output)
- Snapshot-based goldens (semantic scorer matches meaning, not literal values)

**Tooling**
- Python 3.11+
- `uv` for dependency management
- Pydantic v2 for typed contracts throughout
- `structlog` for structured logging
- Docker Compose — one command brings up Postgres + streaming backend + console
  (community MCP servers are spawned on demand, not long-running services)

## Quickstart

### Prerequisites

- Docker Desktop (Postgres + community MCP servers run in containers)
- Python 3.11+
- `uv` for dependency management (`pip install uv` if you don't have it)
- Anthropic API key (`ANTHROPIC_API_KEY`)
- FRED API key (`FRED_API_KEY`) — free at [fred.stlouisfed.org](https://fred.stlouisfed.org/docs/api/api_key.html)
- *Optional:* Langfuse keys (`LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY`) for
  tracing — free at [cloud.langfuse.com](https://cloud.langfuse.com). Omit them
  and tracing is a no-op.

### Setup

Clone and install dependencies:

```bash
git clone https://github.com/ShahaDeven/Market_Pulse.git
cd Market_Pulse
uv sync
```

Copy the env template and fill in your keys:

```bash
cp .env.example .env
# Edit .env — set ANTHROPIC_API_KEY, FRED_API_KEY, and the Postgres
# password (POSTGRES_PASSWORD + the password in DATABASE_URL).
```

Bring up the whole stack — Postgres, the streaming backend, and the console. The
schema migrations in `db/schema/` are applied automatically on the Postgres
container's first boot:

```bash
docker compose up -d --build
```

| service | where |
|---|---|
| Console (React) | <http://localhost:5173> |
| API (FastAPI) | <http://localhost:8000> — `/health`, `/docs` |
| Postgres | `localhost:5433` |

Load the Yelp Open Dataset into Postgres (one-time, ~10 minutes). The dataset is
far too large to ship in the repo, so this step is required before Yelp-domain
queries return data:

```bash
uv run python scripts/load_yelp_data.py
```

Then open <http://localhost:5173> and run a query.

Two notes on the containerized backend:

- It runs on **Linux**, so it gets the durable `AsyncPostgresSaver` checkpointer
  and working Postgres audit/memo writes. (On native Windows the backend falls
  back to an in-process `MemorySaver`: async psycopg needs the Selector event
  loop while MCP stdio subprocesses need the Proactor loop, and they can't share
  one. See `backend/main.py:_checkpointer_kind`.)
- The backend mounts the Docker socket so the agent can spawn the **sec-edgar**
  and **fred** MCP servers (`docker run`, stdio). That grants the container
  control of the host Docker daemon — drop that volume from
  `docker-compose.yml` if you only run Yelp-domain queries.

### Run the agent

Ad-hoc query via CLI:

```bash
uv run python -m agent.cli "Find the top-reviewed coffee shops in Philadelphia"
```

### Develop the console (hot reload)

To run the two halves directly instead of through Docker:

```bash
uv run uvicorn backend.main:app --port 8000     # terminal 1 — API
cd frontend && npm install && npm run dev       # terminal 2 — http://localhost:5173
```

Vite proxies `/runs` and `/health` to the backend, so the browser's `EventSource`
stays same-origin.

### Streamlit UI (fallback)

The original Streamlit reviewer UI is kept as a documented fallback. It browses
past memos and handles HITL approve/reject, but it cannot stream a run live —
the React console supersedes it:

```bash
uv run streamlit run reviewer_ui/app.py
```

### Run the eval suite

```bash
uv run python -m evals.runner   # runs all 6 goldens
uv run python -m evals.scorer   # scores the latest results
```

Results land in `evals/results/` and scored reports in `evals/scored/` (both gitignored).

## Sample queries

Three representative queries from the eval suite:

### 1. Multi-tool SEC query

> "What are Sweetgreen's most recent filings and their key financial metrics?"

The SEC sub-agent invokes `get_recent_filings` and `get_financials` in parallel
using the ticker as identifier. The synthesized memo cites 5 findings — the most
recent 8-K, quarterly revenue, EPS, balance-sheet totals, and operating cash
flow — each with a per-finding citation to the specific tool.


### 2. HITL-triggering vague query

> "Tell me about coffee shops"

With no city specified, the Yelp sub-agent declines to guess. Confidence drops
to 0.0, the graph interrupts, and the reviewer UI surfaces the pause for
approve/reject/retry-with-hint. On auto-approve (via the CLI or eval), the
synthesized memo honestly reports the absence of actionable data rather than
fabricating.


### 3. Three-source multi-domain query

> "How is Sweetgreen performing financially, what's their Philadelphia
> restaurant presence, and what's the current US economic environment?"

The supervisor routes to all three sub-agents (SEC + Yelp + FRED). SEC returns
filings and financials, FRED returns multiple macro indicators (UNRATE,
CPIAUCSL, GDPC1), and Yelp honestly reports that Sweetgreen isn't present in the
2022 Philadelphia snapshot. Synthesis keeps the three domains cleanly separated
— no causal blending like "strong financials reflect the local economy."

_[Screenshot: multi-source memo]_

## Evaluation

The eval suite consists of 6 golden memos exercising the happy path
(single-source and multi-source), edge cases (HITL-triggering vague queries,
geographic mismatch), and multi-domain synthesis (all three sub-agents over one
run). Three semantic dimensions are scored by an LLM judge (Claude Sonnet 4.5,
`temperature=0`): faithfulness (are present findings grounded in tool output?),
citation correctness (does each finding cite a real tool call?), and confidence
calibration (does the memo honestly surface low sub-agent confidence?).

**Current result:** 15–16 of 18 dimension checks pass across runs (~83–89%). The
variance is measured, not estimated — three consecutive scorer runs against the
same pinned input file (`--results` on a fixed `eval_*.json`, so only judge
variance is exercised, not agent variance) produced 16/18, 15/18, 15/18. At
`temperature=0` the Anthropic API still exhibits sampling non-determinism (there
is no seed parameter), and the variance concentrates on a small number of
borderline checks. Rather than add majority-vote judging (3× cost for marginal
stability), the eval reports the observed band.

The failing checks cluster on the low-data borderline queries: the no-tool-call
"no data" path (a vague query with no city) and the multi-domain coverage gap (a
sub-agent that ran but returned no usable finding). On these paths the citation
judge flags the sentinel citation emitted when no real tool was called, and the
faithfulness judge flags findings it can't ground; which specific checks fail
shifts run to run within the 15–16 band. These are accepted artifacts, not
regressions, because the behavior that trips them (surfacing absence honestly
instead of fabricating) is the behavior the system is designed to produce.

Run the suite:

```bash
uv run python -m evals.runner
uv run python -m evals.scorer
```

## Roadmap

- **Durable checkpoints on native Windows** — the containerized (Linux) backend now uses `AsyncPostgresSaver`, so HITL pauses survive restarts there. On native Windows the backend falls back to `MemorySaver`: async psycopg requires the Selector event loop while MCP stdio subprocesses require the Proactor loop, and one process can't have both. Restoring Postgres there means running the saver on a dedicated Selector-loop thread.
- **Coverage scoring** — none of the three current eval dimensions catches a 2-of-3 routing failure on a multi-domain query. Planned as a fourth eval dimension.
- **ReAct sub-agents** — current sub-agents do single-round tool selection (the LLM returns all tool calls in one shot). Migrating to ReAct would let a sub-agent chain tool calls (e.g. resolve ticker → get filings → get financials) rather than fire only in parallel.
- **MCP servers as long-lived services** — every sub-agent invocation cold-starts its MCP server (`uv run` for yelp, `docker run` for sec/fred). Langfuse traces put a single `find_businesses_by_category` span at ~18–26s across runs, against ~1.4–1.8s for its sibling LLM call, so this — not model latency — dominates a run. Running the servers persistently would remove that cost *and* the host Docker socket mount the containerized backend currently needs to spawn them.

## Lessons learned

Building and evaluating MarketPulse surfaced three classes of finding, each
tracked by symptom, root cause, and whether it was fixed or accepted as a known
artifact:

- **Production bugs surfaced by the eval suite** — the SEC tool-selection trap
  (`search_companies` returns empty for many named issuers, so the sub-agent
  never reached the filings tools) and synthesis per-tool truncation (one large
  early tool result evicting later ones from the prompt). Both are fixed; the
  guardrails now live in the sub-agent and synthesis prompts.
- **Scorer / judge issues** — rubric ambiguity between coverage and grounding,
  and the sentinel citation emitted on no-tool paths tripping the citation judge.
- **Methodology observations** — LLM-as-judge non-determinism even at
  `temperature=0`, and the difference between correcting a rubric and merely
  tuning it toward leniency.

