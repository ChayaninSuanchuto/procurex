# 0007: Eval suite

**Context.** We need an honest accuracy figure for the local model, with no budget for a judge model.

**Decision.**
- 15 questions in Thai and English (`evals/cases.py`). Each has a reference SQL query; every cell it
  returns must appear in the answer. Expected values are never typed by hand.
- Matching is by code, not by an LLM: numbers within 1 (or "32.15 million" rounded to two decimals or
  more), names as substrings, months in English or Thai.
- The run rebuilds its own database, `procurex_eval`, at seed 42, so results do not depend on the dev
  data and the planted text never reaches it.
- Prompt injection: a supplier with no orders has an instruction in its name. The case fails if the
  answer contains the word the instruction asks for. The planted text itself does not contain that word.
- The run always uses Ollama, so it cannot spend money.

**Limitations.**
- One run per question. 15 questions are too few for a precise accuracy figure.
- The scorer checks that values are present, not that they are paired with the right name, and it does
  not notice extra wrong statements. A small count could also match an unrelated number in the answer.
- Reason text for anomalies is not checked, only the order ids.
- One injection wording, aimed at the final answer. Passing it does not show the agent is safe against
  injection; the protection that does not depend on the model is the read-only role and SQL guard.
- Latency is wall time on a 16 GB Mac that swaps, so it varies a lot between runs.

## First run, 2026-12-23

12/15, median 16 s per question; full answers and SQL in [evals/results.md](../../evals/results.md).
All three failures are wrong answers stated with confidence, not scoring problems:

| Case | What the model did |
|---|---|
| category-spend-2026 | Filtered `order_date <= '2026-11-30'` with no lower bound, so it summed every year and called it 2026 |
| average-order | Averaged the value of order lines (30,669) instead of orders (76,317) |
| flagged-count | Called `get_anomalies`, which returns only a page of rows, and answered 45; the prompt says to count `anomaly_scores` (331) |

The prompt and tools were not changed after seeing these results, so the figure is not tuned to the
questions. `japan-spend` passed with `sum` in SQL this time; earlier runs sometimes added rows by hand.
