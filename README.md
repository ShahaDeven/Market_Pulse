# MarketPulse

MarketPulse is a multi-agent equity-research system that drafts company-outlook
memos by triangulating three evidence channels — SEC filings, macroeconomic
indicators, and consumer signals — through a LangGraph supervisor routing to
specialist sub-agents over 44 MCP tools. Each sub-agent's output passes through
an LLM-as-judge confidence gate; low-confidence memos pause via LangGraph
interrupts for human review in a Streamlit UI. Every supervisor decision and
tool call lands in a SHA-256 hash-chained audit log. The system is evaluated by
a 6-golden semantic eval suite that scores faithfulness, citation correctness,
and confidence calibration; the current pass rate is 15–16 of 18 dimension
checks across runs.

## Architecture

```mermaid
flowchart TD
    %% ---------- Entry points ----------
    subgraph ENTRY["Entry Points"]
        CLI["CLI<br/>uv run python -m agent.cli"]
        UI["Streamlit Reviewer UI<br/>uv run streamlit run reviewer_ui"]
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
    subgraph PG["PostgreSQL 16 (Docker)"]
        YDATA["businesses · reviews · tips<br/>Yelp Open Dataset · 1.4M+ rows"]
        AUDIT["audit_log<br/>(append-only, hash-chained)"]
        MEMOS["memos<br/>(synthesized artifacts)"]
    end

    %% ---------- Edges across layers ----------
    CLI -->|query| SUP
    UI <-->|approve / edit / reject| HITL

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
    classDef graph fill:#f2f0ff,stroke:#7c4dff,color:#000
    classDef mcp fill:#fff4e5,stroke:#fb8c00,color:#000
    classDef pg fill:#e6f4ea,stroke:#34a853,color:#000

    class CLI,UI entry
    class SUP,YA,SA,FA,CC,HITL,SYN graph
    class YMCP,SMCP,FMCP mcp
    class YDATA,AUDIT,MEMOS pg
```

A user query enters via the CLI or the Streamlit reviewer UI and always starts
at the supervisor. The supervisor decomposes the query and routes to one
specialist sub-agent at a time — `yelp_agent`, `sec_agent`, or `fred_agent` —
looping back through itself to pick the next channel. Each sub-agent selects
tools from its MCP server, executes the selected tool calls in parallel, and
returns findings to `check_confidence`. If a sub-agent's confidence falls below
0.7, `check_confidence` routes to the `hitl` node, which interrupts and pauses
the graph; the reviewer UI surfaces the pause and lets a human approve, reject
(terminal), or retry with a hint. Otherwise control returns to the supervisor.
Once the needed evidence is gathered, the supervisor routes to `synthesize`,
which produces the final memo and ends. Every supervisor decision, tool call,
and HITL event is appended to a SHA-256 hash-chained audit log; the synthesized
memo lands in a `memos` table for the reviewer UI to browse.

The standalone diagram lives at [docs/architecture.md](./docs/architecture.md).

## Key features

- **Supervisor-routed multi-agent architecture** — LangGraph state machine with 3 specialist sub-agents (Yelp, SEC EDGAR, FRED) over 44 MCP tools; the supervisor decomposes queries and routes each evidence channel to its sub-agent in turn, and each sub-agent fires its selected MCP tool calls in parallel.
- **Self-authored MCP server** — the yelp-events server (FastMCP + Postgres) exposes 3 temporal-analytics tools (review velocity over N-week windows, rating deltas between periods, category-scoped business discovery) over 1.4M+ Yelp reviews; it complements two community Dockerized MCP servers for SEC EDGAR and FRED.
- **Structured confidence gating with HITL** — each sub-agent's output is scored 0–1 by an LLM judge (Claude Haiku 4.5, Pydantic-structured output with `score`, `reason`, `data_quality_flags`); scores below 0.7 trigger a LangGraph `interrupt()` that pauses the graph and routes to a Streamlit reviewer UI for approve/reject/retry-with-hint.
- **Hash-chained audit log** — every supervisor decision, tool invocation, and HITL event is appended to Postgres with SHA-256 chaining and advisory locks for concurrent safety; the log is queryable and tamper-evident.
- **Snapshot-based semantic eval** — 6 golden memos scored by an LLM judge across 3 dimensions (faithfulness, citation correctness, confidence calibration); goldens are actual agent-run snapshots (not idealized targets), and the semantic scorer matches meaning rather than literal values.
- **Honest handling of no-data paths** — when a sub-agent has no data to cite (out-of-scope dataset, missing city, empty tool result), synthesis emits a memo that surfaces the absence rather than fabricating; the eval suite includes goldens specifically for these paths and documents the resulting scoring artifacts in [failures.md](./failures.md).

## Tech stack

**Agents & orchestration**
- LangGraph 0.4+ (supervisor + sub-agents, state machine, interrupt-based HITL)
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

**Persistence**
- PostgreSQL 16 (Docker, port 5433)
- psycopg 3 (async) for connection pooling
- 1.75M+ rows across businesses (150K), reviews (1.4M), tips (182K) from the Yelp Open Dataset
- `audit_log` table: append-only, SHA-256 hash-chained, Postgres advisory locks for concurrency
- `memos` table: synthesized artifacts, JSONB payload, indexed for the reviewer UI

**Reviewer UI**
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
- Docker Compose for local dev (Postgres + MCP servers)

## Quickstart

### Prerequisites

- Docker Desktop (Postgres + community MCP servers run in containers)
- Python 3.11+
- `uv` for dependency management (`pip install uv` if you don't have it)
- Anthropic API key (`ANTHROPIC_API_KEY`)
- FRED API key (`FRED_API_KEY`) — free at [fred.stlouisfed.org](https://fred.stlouisfed.org/docs/api/api_key.html)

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

Start Postgres and the community MCP servers. The schema migrations in
`db/schema/` are applied automatically on the Postgres container's first boot:

```bash
docker compose up -d
```

Load the Yelp Open Dataset into Postgres (one-time, takes ~10 minutes):

```bash
uv run python scripts/load_yelp_data.py
```

### Run the agent

Ad-hoc query via CLI:

```bash
uv run python -m agent.cli "Find the top-reviewed coffee shops in Philadelphia"
```

Launch the reviewer UI:

```bash
uv run streamlit run reviewer_ui/app.py
```

The UI browses past memos, submits new queries, and handles HITL approve/reject
when a sub-agent's confidence drops below 0.7.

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
regressions — catalogued in [failures.md](./failures.md) — because the behavior
that trips them (surfacing absence honestly instead of fabricating) is the
behavior the system is designed to produce.

Run the suite:

```bash
uv run python -m evals.runner
uv run python -m evals.scorer
```

## Roadmap

- **PostgresSaver checkpointer** — replace `MemorySaver` so HITL pauses survive process restarts. The in-process checkpointer works for a single-session CLI + UI but doesn't persist across restarts.
- **Coverage scoring** — none of the three current eval dimensions catches a 2-of-3 routing failure on a multi-domain query. Planned as a fourth eval dimension.
- **ReAct sub-agents** — current sub-agents do single-round tool selection (the LLM returns all tool calls in one shot). Migrating to ReAct would let a sub-agent chain tool calls (e.g. resolve ticker → get filings → get financials) rather than fire only in parallel.
- **MCP subprocess cold-start optimization** — the community MCP servers cold-start at ~30–60s per session on Windows/WSL2; the first tool call per session pays this cost.
- **Full containerization** — the agent core still runs on the host (not in Docker) so the CLI and reviewer UI get direct psycopg access without a network hop. Full containerization would simplify deploy but adds a hop.

## Lessons learned

[failures.md](./failures.md) captures the diagnostic findings from building and
evaluating MarketPulse: production bugs surfaced by the eval suite (the SEC
tool-selection trap, synthesis per-tool truncation), scorer/judge issues (rubric
ambiguity between coverage and grounding, sentinel citations on no-tool paths),
and methodology observations (LLM-as-judge non-determinism at `temperature=0`,
rubric correction vs leniency tuning). Each entry documents symptom, root cause,
and whether it was fixed or accepted as a known artifact.

