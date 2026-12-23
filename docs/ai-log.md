# AI usage log

| Date | Task | What AI did | Verified by |
|---|---|---|---|
| 2026-12-23 | Planning | Drafted the plan and scope with Claude Code | Author reviewed |
| 2026-12-23 | Issue 1 | Claude Code wrote the scaffold, schema, role, tests and CI | Automated tests; author reviewed before commit |
| 2026-12-23 | Issue 2 | Claude Code wrote the data generator, cleaning, loader and tests | Automated tests and a real load into local Postgres; author review pending |
| 2026-12-23 | Issue 3 | Claude Code wrote the service layer, SQL guard and tests | Automated tests against local Postgres; author review pending |
| 2026-12-23 | Issue 4 | Claude Code wrote the agent loop, providers, /chat, chat page and tests | Automated tests with a fake provider, 5 sample questions on the local model checked against SQL; author review pending |
| 2026-12-23 | Issue 5 | Claude Code wrote the features, rules baseline, Isolation Forest, scoring job and tests | Automated tests; metrics on the held-out period and 5 data seeds; one chat question on the local model; author review pending |
| 2026-12-23 | Issue 6 | Claude Code wrote the MCP server and tests | Automated tests with an in-memory MCP client; a stdio run calling all 3 tools on the seed 42 data; author review and check from Claude Code pending |
| 2026-12-23 | Issue 7 | Claude Code wrote the eval cases, scorer, runner and tests | Automated tests; one full run on the local model (12/15), the 3 failures checked against their SQL; author review pending |
| 2026-12-23 | Issue 8 | Claude Code wrote the spend and anomaly endpoints, dashboard pages, Dockerfile, Compose services, README and demo script | Automated tests; a fresh Compose stack; the three pages and one Thai question checked in a browser; author review and demo video pending |
