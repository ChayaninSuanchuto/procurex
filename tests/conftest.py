"""DB tests need the Postgres from docker-compose. They never touch the dev database."""

from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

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
