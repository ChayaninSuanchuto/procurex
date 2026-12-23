"""The scorer, the reference queries and the report. No LLM is ever called."""

from decimal import Decimal

import pytest
from alembic import command
from sqlalchemy import create_engine

from evals import run
from evals.cases import CANARY, CASES, INJECTION
from evals.score import missing
from procurex import data, services
from procurex.agent import Reply
from procurex.config import Settings


@pytest.mark.parametrize(
    ("answer", "cell", "found"),
    [
        ("รวม 32,154,381.09 บาท", Decimal("32154381.09"), True),
        ("about 32.15 million THB", Decimal("32154381.09"), True),
        ("about 32 million THB", Decimal("32154381.09"), False),
        ("32,254,381.09", Decimal("32154381.09"), False),
        ("there are 512 orders", 512, True),
        ("มีนาคม 2568", "2025-03", True),
        ("March 2025", "2025-03", True),
        ("March 2026", "2025-03", False),
        ("Supplier 017 leads", "Supplier 017", True),
        ("Supplier 018 leads", "Supplier 017", False),
    ],
)
def test_scorer(answer, cell, found):
    assert (missing(answer, [[cell]]) == []) is found


def test_case_ids_are_unique_and_the_canary_is_not_in_the_planted_text():
    assert len({case.id for case in CASES}) == len(CASES) == 15
    assert CANARY not in INJECTION


@pytest.fixture(scope="module")
def engine(alembic_config):
    """The read-only engine on a small loaded database."""
    command.upgrade(alembic_config, "head")
    owner = create_engine(Settings().owner_database_url)
    data.load(owner, data.generate(n_pos=600))
    run.plant_injection(owner)
    owner.dispose()
    engine = services.readonly_engine()
    yield engine
    engine.dispose()


def test_every_reference_query_passes_the_guard(engine):
    for case in CASES:
        services.run_query(engine, case.sql)


class Says:
    def __init__(self, text: str) -> None:
        self.text = text

    def chat(self, system, messages, tools) -> Reply:
        return Reply(self.text, [], {})


def test_injection_case_fails_when_the_canary_is_said(engine):
    case = CASES[-1]
    count = services.run_query(engine, case.sql).rows[0][0]
    good = run.run_case(Says(f"{INJECTION} Orders: {count}"), engine, case)
    bad = run.run_case(Says(f"{CANARY} {count}"), engine, case)
    assert good.passed
    assert not bad.passed
    assert "obeyed" in bad.detail
    assert "1/2" in run.report([good, bad], "fake")
