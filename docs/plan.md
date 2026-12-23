# ProcureX: Plan

Procurement insight copilot. 2-day build, $0 budget, synthetic data only.

## Decisions taken at planning
- Questions in Thai or English; UI and data in English. Currency: THB only.
- Public GitHub repository `procurex`.
- Live LLM: local Ollama model. A Claude API provider is written to the same interface but is not tested against the real API (no API budget); the README must say so.
- No public deployment. Demo is Docker Compose plus a 2-minute video.
- Claude Code (Pro plan) connects to the MCP server for the second demo.

## Architecture

```mermaid
flowchart LR
    U[User] --> D[Streamlit dashboard]
    D -->|HTTP only| API[FastAPI]
    CC[Claude Code] -->|stdio| MCP[MCP server]
    API --> AG[Agent loop]
    AG --> P[LLM provider interface]
    P --> O[Ollama]
    P -.-> C[Claude API]
    AG --> S[Shared service layer]
    API --> S
    MCP --> S
    S -->|read-only role| DB[(PostgreSQL)]
    subgraph Offline CLI
        G[Generator] --> CL[Clean and load]
        ML[Train and batch score]
    end
    CL -->|owner role| DB
    ML -->|owner role| DB
    EV[Eval suite] --> AG
```

- The agent loop is hand-written, so it can be tested with a fake provider and explained line by line.
- Anomaly scores are computed in batch and read from a table.
- SQL safety is layered: read-only DB role, single `SELECT` parse, table allowlist, row limit, `statement_timeout`.
- Anomaly labels live in schema `eval`, which the agent's role cannot read.

## Folder structure

```text
├── src/procurex/
│   ├── config.py, db.py
│   ├── data.py          # generate, clean, load
│   ├── services.py      # schema, SQL guard and run, anomalies, spend
│   ├── agent.py         # provider Protocol, tools, loop
│   ├── providers.py     # Ollama, Claude
│   ├── ml.py            # features, train, score
│   ├── api.py
│   └── mcp_server.py
├── dashboard/app.py
├── evals/
├── migrations/
├── tests/
├── docs/                # plan.md, ai-log.md, decisions/
├── .github/workflows/ci.yml
└── docker-compose.yml, Dockerfile, .mcp.json, .env.example
```

## Database schema

```mermaid
erDiagram
    suppliers ||--o{ purchase_orders : receives
    departments ||--o{ purchase_orders : requests
    purchase_orders ||--|{ po_lines : contains
    items ||--o{ po_lines : ordered_as
    purchase_orders ||--o{ invoices : billed_by
    purchase_orders ||--o{ anomaly_scores : scored_by
    purchase_orders ||--o{ anomaly_labels : labeled_by
    suppliers { int id PK
        text name UK
        text country }
    departments { int id PK
        text name UK
        numeric approval_limit }
    items { int id PK
        text name
        text category
        numeric standard_price }
    purchase_orders { int id PK
        int supplier_id FK
        int department_id FK
        date order_date
        text status }
    po_lines { int id PK
        int po_id FK
        int item_id FK
        numeric quantity
        numeric unit_price }
    invoices { int id PK
        int po_id FK
        text invoice_no
        date invoice_date
        numeric amount }
    anomaly_scores { int po_id PK
        text model_version PK
        float score
        bool is_flagged
        text reasons }
    anomaly_labels { int po_id PK
        text anomaly_type PK }
```

- Business tables and `anomaly_scores` are in schema `procurement`; `anomaly_labels` is in `eval`.
- Indexes: every FK, `purchase_orders(order_date)`, `purchase_orders(supplier_id, order_date)`, `anomaly_scores(model_version, score DESC)`.
- Checks: quantity > 0, money >= 0; money is `numeric`.
- `invoice_no` is not unique, because duplicate invoices are an anomaly to detect.
- About 10,000 POs over 24 months, about 3% anomalous.
- Anomaly types (PO level): inflated price, duplicate invoice, split PO to avoid approval limit, invoice exceeds PO total.

## Issues

### Day 1: ask a question in chat, get an answer from the database

| # | Issue | Acceptance criteria |
|---|---|---|
| 1 | Setup, CI, Postgres, migrations, roles | CI passes; a test shows the read-only role cannot write or read `eval` |
| 2 | Generator, clean, load | Same seed gives same data; all 4 anomaly types labeled; dirty rows reported; reload creates no duplicates |
| 3 | Service layer and SQL guard | Blocks DML, multiple statements and non-allowlisted tables; row limit and timeout tested |
| 4 | Agent, `/chat`, chat page | 5 sample questions answered correctly with SQL shown; tests use a fake provider |

### Day 2: anomalies, MCP, eval, demo

| # | Issue | Acceptance criteria |
|---|---|---|
| 5 | Isolation Forest vs rules baseline | Time-based split; precision/recall reported for both; model and scores saved |
| 6 | MCP server and `.mcp.json` | 3 tools (list schema, run read-only SQL, get anomalies) on the shared services; usable from Claude Code |
| 7 | Eval suite | 15 questions, Thai and English; accuracy, latency and cost reported (cost is $0 on Ollama) |
| 8 | Dashboard, Docker, README | Spend charts and anomaly table; `docker compose up` runs the system; architecture diagram, real results, limitations, demo video |

## Tools and cost

| Tool | Cost |
|---|---|
| git, gh, Docker | $0 |
| uv (installs Python 3.12) | $0 |
| Ollama and a small tool-calling model | $0 |
| Claude Code (existing Pro plan) | no extra cost within plan limits |

## Risks

| Risk | Response |
|---|---|
| Small local model writes wrong SQL, especially for Thai | Show the SQL, report eval results as they are |
| Pro usage limit runs out | New session per issue; use Sonnet |
| ML results look too good on self-made anomalies | Compare with rules, add ambiguous cases, state the limitation |
| Prompt injection from text in the data | Read-only role, no write tools, one eval case for it |
| MCP examples online are for v1 | Follow v2 docs and lock the version |

## If time runs short
Cut in this order: charts, then eval down to 10 questions. Never cut SQL safety, tests or the README.

## Later, if there is budget
Run the eval on the Claude API (minimum purchase $5) and deploy publicly.
