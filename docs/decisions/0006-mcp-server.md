# 0006: MCP server

**Context.** Claude Code must be able to query the data without a second, weaker path to the database.

**Decision.**
- `mcp_server.py` uses the MCP Python SDK v2 (`MCPServer`) over stdio. It opens no network port.
- `run_sql` and `get_anomalies` call the agent's `run_tool`, so the SQL guard, read-only role,
  50-row limit, timeout and result format are the same as in the chat.
- `list_schema` returns the service result as it is. A client that has no system prompt needs it.
- A rejected or failed query is a `ToolError`, so the client sees a failed call and the reason.

**Consequences.**
- The MCP server imports from the agent module; a change to `run_tool` changes both.
- There is no `spend` tool: the plan asks for three tools, and `run_sql` covers it.
- Query results go to the model behind the MCP client, which may be remote.
