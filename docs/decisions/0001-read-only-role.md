# 0001: The agent connects with a read-only role

**Context.** An LLM writes the SQL, so its output is untrusted.

**Decision.** The agent's role has only `USAGE` and `SELECT` on schema `procurement`. It has no access to
schema `eval` (ground truth) and no temporary tables. It also defaults to read-only transactions with a
5 s statement timeout.

**Consequences.** Grants are the real barrier. A session can change `default_transaction_read_only` and
`statement_timeout` itself (including through `SELECT set_config(...)`), so the SQL guard (issue 3) must
block such calls.
