# 0003: SQL guard

**Context.** The SQL is written by an LLM, so it is untrusted. The read-only role (0001) stops writes,
but a session can still change its own `statement_timeout` and read-only default.

**Decision.**
- Parse with `pglast`, which wraps PostgreSQL's own parser, instead of regex or a separate SQL parser.
- Default deny: one `SELECT`, and only listed node types, tables, functions and cast types.
- Run in a `READ ONLY` transaction with `SET LOCAL statement_timeout`, then roll back.
- Fetch through a server-side cursor, at most 500 rows.

**Consequences.**
- Some valid queries are rejected (for example `generate_series` or `current_user`). Extend the lists
  when a real question needs it.
- `pglast` 8 parses PostgreSQL 18 and the server is 19: newer syntax is rejected.
- `pglast` is GPL-3.0-or-later. Distributing this project together with it follows the GPL's terms.
- Not limited: memory and temporary files used by one query within its time limit.
