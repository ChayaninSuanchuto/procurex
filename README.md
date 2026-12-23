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
uv run pytest
```

## Layout

| Path | Contents |
|---|---|
| `src/procurex/` | Application code: settings, database models, data generator and loader, services and SQL guard |
| `migrations/` | Alembic migrations: tables, indexes, database roles |
| `tests/` | Tests; they create and drop their own `procurex_test` database |
| `docs/` | Plan, decision records, AI usage log |

## Data

About 10,000 synthetic purchase orders over 24 months, about 3% of them anomalous. The generator also
injects dirty rows; the loader prints what it fixed or rejected and why.
See [docs/decisions/0002-synthetic-data.md](docs/decisions/0002-synthetic-data.md).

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
