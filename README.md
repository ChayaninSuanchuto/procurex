# ProcureX

Ask questions about procurement data in natural language. Work in progress; see [docs/plan.md](docs/plan.md).
All data is synthetic.

## Run locally

Needs Docker and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env
docker compose up -d --wait
uv sync
uv run alembic upgrade head
uv run python -m procurex.data --seed 42   # replaces all data
uv run python -m procurex.ml              # scores orders for anomalies; rerun after a reload
uv run pytest
```

## Chat

Needs [Ollama](https://ollama.com) running and the model pulled (6.6 GB):

```bash
ollama pull qwen3.5:9b-q4_K_M
```

```bash
uv run uvicorn procurex.api:app
```

In a second terminal:

```bash
uv run streamlit run dashboard/app.py
```

The provider and model are set in `.env` (see `.env.example`). The Claude API provider
(`LLM_PROVIDER=claude`) has **not been tested against the real API**: there is no API budget.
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

Set up the database first (see "Run locally"). The repository's [.mcp.json](.mcp.json) already
registers the server. It holds no secrets; the server reads `.env`.

Run `claude` in the repository root, approve the `procurex` server when asked, check it with `/mcp`,
then ask for example "Using procurex, which 5 orders look most suspicious, and why?".

Query results are sent to the model that Claude Code uses, which is not local. The data here is synthetic.

## Layout

| Path | Contents |
|---|---|
| `src/procurex/` | Application code: settings, database models, data generator and loader, services and SQL guard, agent, LLM providers, anomaly detection, REST API, MCP server |
| `evals/` | Eval suite for the agent, with the latest results |
| `dashboard/` | Streamlit chat page; talks to the REST API only |
| `migrations/` | Alembic migrations: tables, indexes, database roles |
| `tests/` | Tests; they create and drop their own `procurex_test` database |
| `docs/` | Plan, decision records, AI usage log |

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

**Port 5432 is already in use.** Stop the other Postgres, or change the mapping in `docker-compose.yml`
to `127.0.0.1:5433:5432` and use port 5433 in both URLs in `.env`.
