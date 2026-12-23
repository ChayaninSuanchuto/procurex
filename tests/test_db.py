"""Needs the Postgres from docker-compose. Uses its own database, never the dev one."""

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from procurex.config import Settings

TEST_DB = "procurex_test"


def _for_test_db(url: str) -> str:
    return make_url(url).set(database=TEST_DB).render_as_string(hide_password=False)


@pytest.fixture(scope="module")
def alembic_config():
    """A fresh, empty test database, with the settings pointed at it."""
    settings = Settings()
    admin = create_engine(settings.owner_database_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)"))
        conn.execute(text(f"CREATE DATABASE {TEST_DB}"))

    with pytest.MonkeyPatch.context() as env:
        env.setenv("OWNER_DATABASE_URL", _for_test_db(settings.owner_database_url))
        env.setenv(
            "READONLY_DATABASE_URL", _for_test_db(settings.readonly_database_url)
        )
        yield Config(Path(__file__).parents[1] / "alembic.ini")

    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE {TEST_DB} WITH (FORCE)"))
    admin.dispose()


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
