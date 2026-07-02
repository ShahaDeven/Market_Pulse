# MarketPulse — Architecture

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

A LangGraph supervisor routes each query across three evidence channels — Yelp
consumer-sentiment (local FastMCP server over a 1.4M+ row Postgres dataset),
SEC EDGAR filings, and FRED macro indicators (both via Dockerized community MCP
servers). Sub-agent outputs are scored on a 5-axis confidence rubric;
low-confidence memos pause at a durable checkpoint and route to a Streamlit
reviewer UI for human approve/edit/reject before resuming. Every supervisor
decision, tool call, and HITL event is written to an append-only, hash-chained
`audit_log`; published memos land in the `memos` table.
