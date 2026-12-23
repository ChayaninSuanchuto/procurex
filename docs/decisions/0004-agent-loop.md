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

**Prompt change, same day.** The failed queries were all wrong joins, and each one costs an extra model
call. The prompt now lists foreign keys, one example query and the coded values (country, status).

- First SQL right without a retry: 2 of 5 before, 5 of 5 after (one run each).
- Two new questions: invoices in March 2025 was right. Spend with Japanese suppliers first returned
  0 THB (the model searched for 'Japan', the data has 'JP'). With the coded values the filter is right,
  but the model lists each supplier and adds them up itself instead of in SQL. The sum was right once.
- Response times are not compared: the machine was swapping (about 10 GB) and output speed moved between
  7 and 10 tokens per second.

Five easy questions are a smoke test, not an accuracy measure; the eval suite (issue 7 in
`docs/plan.md`) does that. Anomaly questions have no data until the model in issue 5 writes scores.
