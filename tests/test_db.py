"""Migrations and what the agent's role may do."""

import pytest
from alembic import command
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from procurex.config import Settings


@pytest.fixture(scope="module")
def agent(alembic_config):
    """Connection pool for the read-only role on a migrated database."""
    command.upgrade(alembic_config, "head")
    engine = create_engine(Settings().readonly_database_url)
    yield engine
    engine.dispose()


def test_migrations_roundtrip_and_match_models(alembic_config):
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
    command.check(alembic_config)  # fails if db.py and the migrations disagree


def test_agent_can_read_business_tables(agent):
    with agent.connect() as conn:
        assert conn.scalar(text("SELECT count(*) FROM suppliers")) == 0
        assert conn.scalar(text("SHOW statement_timeout")) == "5s"


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO suppliers (name, country) VALUES ('x', 'TH')",
        "UPDATE suppliers SET name = 'x'",
        "DELETE FROM suppliers",
        "CREATE TABLE procurement.hack (id int)",
        "CREATE TEMP TABLE hack (id int)",
        "SELECT * FROM eval.anomaly_labels",
    ],
)
def test_agent_is_blocked(agent, statement):
    with agent.connect() as conn:
        # A session can switch this off, so the grants must hold without it.
        conn.execute(text("SET default_transaction_read_only = off"))
        conn.commit()
        with pytest.raises(DBAPIError, match="permission denied"):
            conn.execute(text(statement))
