"""The SQL guard, the read limits and the service queries."""

import threading
from datetime import date

import pytest
from alembic import command
from sqlalchemy import create_engine, insert, text
from sqlalchemy.exc import DBAPIError

from procurex import data, services
from procurex.config import Settings
from procurex.db import AnomalyScore


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM suppliers",
        "SELECT * FROM procurement.suppliers;",
        "SELECT count(*), sum(amount)::numeric(14,2) FROM invoices -- note",
        (
            "SELECT s.name FROM suppliers s JOIN purchase_orders p ON p.supplier_id = s.id"
            " WHERE s.name ILIKE 'sup%' AND p.order_date BETWEEN '2025-01-01' AND now()"
        ),
        (
            "WITH t AS (SELECT po_id, sum(quantity * unit_price) AS v FROM po_lines"
            " GROUP BY po_id) SELECT max(v), extract(year FROM date '2025-01-01') FROM t"
        ),
        "SELECT name, rank() OVER (ORDER BY standard_price DESC) FROM items",
        "SELECT CASE WHEN EXISTS (SELECT 1 FROM invoices) THEN 1 ELSE 0 END",
        "SELECT name FROM suppliers UNION SELECT name FROM departments",
    ],
)
def test_guard_allows(sql):
    services.check_sql(sql)


@pytest.mark.parametrize(
    "sql",
    [
        # not one SELECT
        "",
        "not sql",
        "SELECT 1; SELECT 2",
        "SELECT 1; DROP TABLE suppliers",
        "EXPLAIN SELECT 1",
        "COPY suppliers TO STDOUT",
        "SET statement_timeout = 0",
        "RESET ALL",
        "BEGIN",
        "DO $$ BEGIN END $$",
        # DML and DDL, also hidden inside a SELECT
        "INSERT INTO suppliers (name, country) VALUES ('x', 'TH')",
        "UPDATE suppliers SET name = 'x'",
        "DELETE FROM suppliers",
        "TRUNCATE suppliers",
        "DROP TABLE suppliers",
        "CREATE TABLE t AS SELECT 1",
        "GRANT SELECT ON suppliers TO public",
        "WITH d AS (DELETE FROM suppliers RETURNING *) SELECT * FROM d",
        "SELECT * INTO copy FROM suppliers",
        "SELECT * FROM suppliers FOR UPDATE",
        # other schemas and system catalogs
        "SELECT * FROM eval.anomaly_labels",
        "SELECT * FROM public.alembic_version",
        "SELECT * FROM information_schema.tables",
        "SELECT * FROM pg_catalog.pg_authid",
        "SELECT * FROM pg_roles",
        "SELECT * FROM procurex.procurement.suppliers_x",
        "SELECT * FROM unknown_table",
        "SELECT * FROM suppliers WHERE id IN (SELECT oid FROM pg_class)",
        # a CTE name only counts inside its scope; outside it means the catalog
        "SELECT (WITH pg_roles AS (SELECT 1) SELECT 1), * FROM pg_roles",
        "SELECT 'pg_authid'::regclass",
        "SELECT 'x'::procurement.suppliers",
        # functions
        "SELECT set_config('statement_timeout', '0', false)",
        "SELECT pg_catalog.set_config('default_transaction_read_only', 'off', false)",
        "SELECT \"set_config\"('statement_timeout', '0', false)",
        "SELECT name FROM suppliers WHERE set_config('a.b', 'c', false) = 'c'",
        "WITH t AS (SELECT set_config('a.b', 'c', false)) SELECT 1",
        "SELECT pg_sleep(10)",
        "SELECT current_setting('statement_timeout')",
        "SELECT pg_read_file('/etc/passwd')",
        "SELECT query_to_xml('SELECT 1', true, true, '')",
        "SELECT public.count(*) FROM suppliers",
        "SELECT repeat('x', 1000000000)",
        "SELECT * FROM generate_series(1, 1000000000)",
        "SELECT regclass('pg_authid')",
        "SELECT current_user",
        # hidden deep in a query
        "SELECT name FROM suppliers UNION SELECT set_config('a.b', 'c', false)",
        "SELECT count(*) FILTER (WHERE pg_sleep(9) IS NULL) FROM suppliers",
        "SELECT id FROM suppliers ORDER BY pg_sleep(9)",
        "SELECT id FROM suppliers LIMIT (SELECT count(*) FROM pg_class)",
        "SELECT sum(id) OVER (PARTITION BY pg_sleep(9)) FROM suppliers",
        "SELECT * FROM suppliers s JOIN items i ON pg_sleep(9) IS NULL",
        "SELECT * FROM suppliers TABLESAMPLE system (1)",
    ],
)
def test_guard_blocks(sql):
    with pytest.raises(services.SQLNotAllowed):
        services.check_sql(sql)


def test_long_sql_cannot_crash_the_parser():
    too_long = "SELECT 1" + "+1" * services.MAX_SQL_CHARS
    with pytest.raises(services.SQLNotAllowed, match="longer"):
        services.check_sql(too_long)

    # The deepest tree that fits, on a small server thread; a crash kills pytest.
    deepest = "SELECT 1" + "+1" * ((services.MAX_SQL_CHARS - 8) // 2)
    old = threading.stack_size(1024 * 1024)
    try:
        thread = threading.Thread(target=services.check_sql, args=(deepest,))
        thread.start()
        thread.join()
    finally:
        threading.stack_size(old)


@pytest.fixture(scope="module")
def engine(alembic_config):
    """The read-only engine on a small loaded database with two scores."""
    command.upgrade(alembic_config, "head")
    owner = create_engine(Settings().owner_database_url)
    data.load(owner, data.generate(n_pos=200))
    score = {"reasons": "test", "model_version": "v1"}
    with owner.begin() as conn:
        conn.execute(
            insert(AnomalyScore),
            [
                score | {"po_id": 1, "score": 0.9, "is_flagged": True},
                score | {"po_id": 2, "score": 0.1, "is_flagged": False},
            ],
        )
    owner.dispose()
    engine = services.readonly_engine()
    yield engine
    engine.dispose()


def test_rows_are_limited(engine):
    result = services.run_query(engine, "SELECT id FROM suppliers ORDER BY id", 3)
    assert (result.columns, result.rows, result.truncated) == (
        ["id"],
        [[1], [2], [3]],
        True,
    )
    result = services.run_query(engine, "SELECT id FROM departments", 8)
    assert (len(result.rows), result.truncated) == (8, False)


def test_percent_and_colon_are_literal(engine):
    result = services.run_query(
        engine, "SELECT ':a 100%', count(*) FROM suppliers WHERE name LIKE 'Sup%'"
    )
    assert result.rows == [[":a 100%", 200]]


def test_time_is_limited(engine):
    endless = (
        "WITH RECURSIVE r AS (SELECT 1 AS n UNION ALL SELECT n FROM r)"
        " SELECT count(*) FROM r"
    )
    with pytest.raises(DBAPIError, match="statement timeout"):
        services.run_query(engine, endless, timeout_ms=100)


def test_transaction_is_read_only_even_if_the_session_is_not(engine):
    with engine.connect() as conn:
        conn.execute(text("SET default_transaction_read_only = off"))
        conn.execute(text("SET statement_timeout = 0"))
        conn.commit()
    with services._read(engine) as conn:
        assert conn.scalar(text("SHOW transaction_read_only")) == "on"
        assert conn.scalar(text("SHOW statement_timeout")) == "5s"
    engine.dispose()  # drop the altered session


def test_list_schema_has_no_ground_truth():
    schema = services.list_schema()
    assert set(schema) == set(services.TABLES)
    assert "anomaly_labels" not in schema


def test_get_anomalies(engine):
    result = services.get_anomalies(engine)
    assert [row[0] for row in result.rows] == [1]
    assert services.get_anomalies(engine, model_version="none").rows == []


@pytest.mark.parametrize("by", ["supplier", "department", "category", "month"])
def test_spend(engine, by):
    result = services.spend(engine, by)
    total = services.run_query(
        engine, "SELECT sum(quantity * unit_price) FROM po_lines"
    ).rows[0][0]
    assert result.columns == [by, "spend"]
    assert float(sum(row[1] for row in result.rows)) == pytest.approx(
        float(total), 1e-6
    )


def test_spend_filters_dates_and_checks_group(engine):
    assert services.spend(engine, start=date(2030, 1, 1)).rows == []
    assert services.spend(engine, end=date(2000, 1, 1)).rows == []
    with pytest.raises(ValueError):
        services.spend(engine, "country")
