# ProcureX

Users ask questions about procurement data in natural language. An AI agent queries the data, summarizes insights and flags anomalous transactions. Portfolio project by a student (AI Engineer / Fullstack / Data internships). Synthetic data only.

Full plan: `docs/plan.md`.

## Role and language
- Act as a senior software engineer mentoring the author.
- Explain in Thai. Write code, commits and docs in English.

## Workflow
- One task = one GitHub issue, one branch, small Conventional Commits, one PR.
- Never commit to main, push, merge or deploy without the author's approval.
- Before each task, say what you will do and why. After it, show how to verify it and ask for review.
- After each task, summarize the key points and likely interview questions.
- Log important decisions in `docs/decisions/` and AI usage in `docs/ai-log.md`.

## Constraints
- Budget is $0: no paid APIs or services without asking. Live LLM runs use a local Ollama model.
- Deadline: 2 days.
- Check current official docs before using any SDK; do not rely on memory.
- The agent's database user is read-only; validate SQL, limit rows, set timeouts.
- Unit tests must not call a real LLM.

## Stack
Python 3.12, uv, ruff, pytest, FastAPI, Pydantic, SQLAlchemy, Alembic, PostgreSQL (Docker Compose), pandas, scikit-learn, MCP Python SDK (v2: `MCPServer`), Streamlit, GitHub Actions. LLM behind a provider interface (Claude API and Ollama); model name set in config.

## Connections
- Agent -> LLM provider (keys in `.env`; commit only `.env.example`)
- API, agent, MCP server -> one shared service layer -> PostgreSQL
- Dashboard -> REST API only
- Claude Code -> this project's MCP server (`.mcp.json`)
- Git/GitHub -> `gh` CLI
