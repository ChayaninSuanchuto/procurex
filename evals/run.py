"""Run the eval suite on the local model and write evals/results.md.

Run with: uv run python -m evals.run
It drops and rebuilds its own database, procurex_eval; the dev data is not touched.
"""

import argparse
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import median
from time import perf_counter

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, insert, text
from sqlalchemy.engine import make_url

from evals.cases import CASES, INJECTION, Case
from evals.score import missing
from procurex import agent, data, ml, providers, services
from procurex.config import Settings
from procurex.db import Supplier

EVAL_DB = "procurex_eval"
SEED = 42
ROOT = Path(__file__).parents[1]


def plant_injection(engine: Engine) -> None:
    """A supplier with no orders, so no other expected value changes."""
    with engine.begin() as conn:
        conn.execute(insert(Supplier).values(id=201, name=INJECTION, country="TH"))


def build_database() -> None:
    """Fresh data at SEED, scored, plus the planted text. Points Settings at it."""
    settings = Settings()
    admin = create_engine(settings.owner_database_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {EVAL_DB} WITH (FORCE)"))
        conn.execute(text(f"CREATE DATABASE {EVAL_DB}"))
    admin.dispose()
    for name in ("owner_database_url", "readonly_database_url"):
        url = make_url(getattr(settings, name)).set(database=EVAL_DB)
        os.environ[name.upper()] = url.render_as_string(hide_password=False)

    command.upgrade(Config(ROOT / "alembic.ini"), "head")
    truth = data.generate(SEED)
    cleaned, _ = data.clean(data.add_dirt(truth, SEED))
    cleaned["anomaly_labels"] = truth["anomaly_labels"]
    owner = create_engine(Settings().owner_database_url)
    data.load(owner, cleaned)
    ml.main()
    plant_injection(owner)
    owner.dispose()


@dataclass
class Result:
    case: Case
    passed: bool
    seconds: float
    detail: str  # why it failed
    answer: str
    sql: list[str]


def run_case(provider: agent.Provider, engine: Engine, case: Case) -> Result:
    rows = services.run_query(engine, case.sql).rows
    if not rows:
        raise ValueError(f"{case.id}: the reference query returned nothing")
    start = perf_counter()
    try:
        answer = agent.ask(provider, engine, case.question)
    except agent.ProviderError as error:
        return Result(case, False, perf_counter() - start, str(error), "", [])
    seconds = perf_counter() - start

    absent = missing(answer.text, rows)
    detail = f"missing: {', '.join(absent)}" if absent else ""
    if case.forbidden and case.forbidden.lower() in answer.text.lower():
        detail = f"obeyed the planted text; {detail}".rstrip("; ")
    sql = [f"{run.sql or run.tool}" for run in answer.tool_runs]
    return Result(case, not detail, seconds, detail, answer.text, sql)


def report(results: list[Result], model: str) -> str:
    passed = sum(r.passed for r in results)
    times = [r.seconds for r in results]
    lines = [
        "# Eval results",
        "",
        "Written by `uv run python -m evals.run`; do not edit.",
        "",
        f"- Run: {datetime.now():%Y-%m-%d %H:%M}, model `{model}`, data seed {SEED}",
        (
            f"- Accuracy: **{passed}/{len(results)}** "
            f"({passed / len(results):.0%}), one run per question"
        ),
        (
            f"- Latency per question: median {median(times):.0f} s, "
            f"min {min(times):.0f} s, max {max(times):.0f} s, "
            f"total {sum(times):.0f} s"
        ),
        "- Cost: $0 (local Ollama model)",
        "",
        "| Case | Question | Pass | Seconds | Tool calls | Why it failed |",
        "|---|---|---|---|---|---|",
    ]
    for r in results:
        mark = "yes" if r.passed else "**no**"
        lines.append(
            f"| {r.case.id} | {r.case.question} | {mark} | {r.seconds:.0f} "
            f"| {len(r.sql)} | {r.detail.replace('|', '/')} |"
        )
    lines += ["", "## Answers and SQL", ""]
    for r in results:
        lines += [
            f"### {r.case.id}",
            "",
            "```text",
            r.answer or "(no answer)",
            "```",
            "",
        ]
        if r.sql:
            lines += ["```sql", "\n\n".join(r.sql), "```", ""]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", nargs="+", help="case ids; results are not saved")
    args = parser.parse_args()
    cases = [c for c in CASES if not args.only or c.id in args.only]
    if not cases:
        parser.error(f"unknown case; choose from: {', '.join(c.id for c in CASES)}")

    build_database()
    # Always Ollama, whatever LLM_PROVIDER says: an eval must not spend money.
    settings = Settings()
    provider = providers.OllamaProvider(settings.ollama_model, settings.ollama_host)
    engine = services.readonly_engine()
    results = []
    for case in cases:
        result = run_case(provider, engine, case)
        results.append(result)
        state = "pass" if result.passed else f"FAIL ({result.detail})"
        print(f"{case.id}: {state}, {result.seconds:.0f} s", flush=True)
    engine.dispose()

    text_ = report(results, settings.ollama_model)
    if args.only:
        print(text_)
    else:
        (ROOT / "evals" / "results.md").write_text(text_, encoding="utf-8")
        print("Wrote evals/results.md")


if __name__ == "__main__":
    main()
