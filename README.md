# ProcureX

Ask questions about procurement data in Thai or English. An AI agent writes the SQL, runs it through
a guard on a read-only database role, and shows the query next to the answer. A dashboard shows spend
and the purchase orders flagged as anomalous. A portfolio project; **all data is synthetic**.

## Architecture

```mermaid
flowchart LR
    U[User] --> D[Streamlit dashboard]
    D -->|HTTP only| API[FastAPI]
    CC[Claude Code] -->|stdio| MCP[MCP server]
    API --> AG[Agent loop]
    AG --> P[LLM provider interface]
    P --> O[Ollama on the host]
    P -.->|untested| C[Claude API]
    AG --> S[Shared service layer]
    API --> S
    MCP --> S
    S -->|read-only role| DB[(PostgreSQL)]
    subgraph init [One-off jobs, owner role]
        G[Migrate] --> CL[Generate, clean, load] --> ML[Score anomalies]
    end
    ML --> DB
    EV[Eval suite] --> AG
```

## Results

| What | Result | Details |
|---|---|---|
| Agent accuracy, 15 Thai/English questions | 12/15, one run per question, local 9B model | [evals/results.md](evals/results.md) |
| Latency per question | median 16 s on a Mac | same run |
| Anomaly detection, held-out 6 months | precision 0.90, recall 1.00 | [decision 0005](docs/decisions/0005-anomaly-detection.md) |

Read the anomaly numbers with care: the same author wrote the injected anomalies and the rules that
catch them, so they are **not evidence of detecting real fraud**.

## Quick start

Needs [Docker](https://docs.docker.com/get-started/get-docker/) with Compose. The chat also needs
[Ollama](https://ollama.com) running on the host; the other pages work without it.

```bash
git clone https://github.com/ChayaninSuanchuto/procurex.git
```

```bash
cd procurex && cp .env.example .env
```

```bash
ollama pull qwen3.5:9b-q4_K_M
```

```bash
docker compose up --build --wait
```

Then open <http://127.0.0.1:8501>. The API documentation is at <http://127.0.0.1:8000/docs>.
The model is a 6.6 GB download, and one answer takes from several seconds to about a minute.

- Every `up` reloads the synthetic data (seed 42) and scores it again, **replacing what was there**.
- Ports are published on `127.0.0.1` only. The API has **no authentication**; do not expose it.
- Stop with `docker compose down`; add `-v` to delete the database too.

## Dashboard

| Page | Shows |
|---|---|
| Chat | The answer, the SQL the model ran and its rows |
| Spend | Spend per month, department, category and the top 10 suppliers, for a date range |
| Anomalies | Flagged purchase orders with score and reasons |

The dashboard talks to the REST API only (`POST /chat`, `GET /spend`, `GET /anomalies`).

## Limitations

- A small local model makes mistakes: it got 3 of 15 eval questions wrong while sounding sure.
  Check the SQL under each answer.
- Each chat question is independent; the agent does not see earlier turns.
- The Claude API provider (`LLM_PROVIDER=claude`) has **not been tested against the real API**:
  there is no API budget.
- No authentication, no public deployment.
- Data, anomalies and results are synthetic.

## Development

Needs Docker and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env
docker compose up -d --wait db
uv sync
uv run alembic upgrade head
uv run python -m procurex.data --seed 42   # replaces all data
uv run python -m procurex.ml              # scores orders for anomalies; rerun after a reload
uv run pytest
```

To run the API and dashboard without their containers:

```bash
uv run uvicorn procurex.api:app
```

In a second terminal:

```bash
uv run streamlit run dashboard/app.py
```

The provider and model are set in `.env` (see `.env.example`).
See [docs/decisions/0004-agent-loop.md](docs/decisions/0004-agent-loop.md).

## Eval

15 questions in Thai and English against the local model, including one prompt-injection case. Needs
the database container and Ollama. It takes several minutes and uses its own database.

```bash
uv run python -m evals.run
uv run python -m evals.run --only japan-spend   # some cases; prints, does not save
```

Latest results: [evals/results.md](evals/results.md). How answers are scored, and what that misses:
[docs/decisions/0007-eval-suite.md](docs/decisions/0007-eval-suite.md).

## Use it from Claude Code (MCP)

The MCP server gives Claude Code three tools: `list_schema`, `run_sql` and `get_anomalies`.
They go through the same SQL guard and read-only role as the chat. Ollama is not needed.

Needs uv, and the database set up first (see "Quick start" or "Development"). The repository's [.mcp.json](.mcp.json) already
registers the server. It holds no secrets; the server reads `.env`.

Run `claude` in the repository root, approve the `procurex` server when asked, check it with `/mcp`,
then ask for example "Using procurex, which 5 orders look most suspicious, and why?".

Query results are sent to the model that Claude Code uses, which is not local. The data here is synthetic.

## Layout

| Path | Contents |
|---|---|
| `src/procurex/` | Application code: settings, database models, data generator and loader, services and SQL guard, agent, LLM providers, anomaly detection, REST API, MCP server |
| `evals/` | Eval suite for the agent, with the latest results |
| `dashboard/` | Streamlit dashboard; talks to the REST API only |
| `migrations/` | Alembic migrations: tables, indexes, database roles |
| `tests/` | Tests; they create and drop their own `procurex_test` database |
| `docs/` | Plan, decision records, AI usage log, demo script |

## Data

About 10,000 synthetic purchase orders over 24 months, about 3% of them anomalous. The generator also
injects dirty rows; the loader prints what it fixed or rejected and why.
See [docs/decisions/0002-synthetic-data.md](docs/decisions/0002-synthetic-data.md).

## Anomaly detection

Rules and an Isolation Forest, fitted on the first 18 months and measured on the last 6. On this
synthetic data the rules win, because they mirror how the anomalies were generated; an order is
flagged if either fires. Numbers and limitations:
[docs/decisions/0005-anomaly-detection.md](docs/decisions/0005-anomaly-detection.md).

## Database roles

| Role | Setting | Used by | Access |
|---|---|---|---|
| `procurex` | `OWNER_DATABASE_URL` | migrations, offline jobs | owns the database |
| `procurex_agent` | `READONLY_DATABASE_URL` | API, agent, MCP server | `SELECT` on schema `procurement` only |

See [docs/decisions/0001-read-only-role.md](docs/decisions/0001-read-only-role.md).
SQL written by the agent also passes a guard: [docs/decisions/0003-sql-guard.md](docs/decisions/0003-sql-guard.md).

## Troubleshooting

**A port is already in use.** For Compose, set `DB_PORT`, `API_PORT` or `DASHBOARD_PORT` in `.env`.
If you change `DB_PORT`, also change the port in both database URLs there (used outside Docker).

**The chat says it cannot reach Ollama.** Check that Ollama is running and the model is pulled. On
Linux, Ollama must listen on an address the containers can reach, for example
`OLLAMA_HOST=0.0.0.0 ollama serve`; that also exposes it to your network unless a firewall blocks it.
Linux has not been tested.

**`password authentication failed for user "procurex_agent"`.** `AGENT_DB_PASSWORD` in `.env` differs
from the password in `READONLY_DATABASE_URL` used when the database was first migrated.
