# 0008: Dashboard over REST, and one Compose command

**Context.** The dashboard may only use the REST API, and a stranger must be able to run everything.

**Decision.**
- `GET /spend` and `GET /anomalies` return the service layer's `QueryResult`; the MCP server, the
  agent and the dashboard share one set of queries.
- Charts use Streamlit's built-in `st.bar_chart`, each with a table of the same numbers.
- One image for the API, dashboard and a one-off `init` service that migrates, loads and scores.
  Only `init` gets the owner's database URL; `api` gets the read-only one.
- `init` reloads the data on every `up`. The data is synthetic and seeded, so this is simpler than
  detecting what is already there.
- Ollama runs on the host: Docker on macOS cannot use the GPU. Containers reach it through
  `host.docker.internal`.

**Consequences.**
- Anything changed in the database is lost on the next `up`.
- Ports are bound to `127.0.0.1` because the API has no authentication.
- `OWNER_DATABASE_URL` is now optional in the settings, so the API can start without it.
