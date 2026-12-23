# 0004: Agent loop and providers

**Context.** A small local model and the Claude API must be interchangeable, and tests must not call
either.

**Decision.**
- A hand-written loop (`agent.py`) over a two-method `Provider` protocol. Messages stay in each
  provider's own format, so nothing is translated back and forth (Claude thinking blocks return unchanged).
- Two tools: `run_sql` (through the SQL guard) and `get_anomalies`. The schema goes in the system
  prompt, which saves a tool round.
- At most 5 tool rounds and 50 rows per result.
- Tool errors go back to the model so it can correct its query.
- Ollama: `think=False`, `temperature=0`, `num_ctx=8192` (the default below 24 GB is 4k).

**Consequences.**
- A correct-looking answer can still come from wrong SQL, which is why the SQL is shown.
- `/chat` answers each question on its own; there is no conversation memory.
- The API has no authentication. It is for local use and binds to 127.0.0.1 by default.
- The Claude provider is untested against the real API (no API budget).

## Sample questions, 2026-12-23

`qwen3.5:9b-q4_K_M` on a 16 GB Apple Silicon Mac, through `POST /chat`, seed 42 data. One run each,
checked by hand against SQL run as the database owner.

| Question | Result | Failed queries before the right one | Time |
|---|---|---|---|
| ยอดใช้จ่ายรวมทั้งหมดเป็นเท่าไร | correct | 0 | 17 s |
| Which 5 suppliers have the highest spend? | correct | 1 (wrong join column) | 24 s |
| แผนก IT มีใบสั่งซื้อกี่ใบในปี 2025 | correct | 0 | 10 s |
| What was the total spend per category in 2026? | correct | 1 (wrong join column) | 26 s |
| เดือนไหนมียอดใช้จ่ายสูงสุด และเป็นเงินเท่าไร | correct | 1 (missing join) | 20 s |

Five easy questions are a smoke test, not an accuracy measure; the eval suite (issue 7 in
`docs/plan.md`) does that. Anomaly questions have no data until the model in issue 5 writes scores.
