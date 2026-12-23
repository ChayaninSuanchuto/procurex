"""Shared service layer for the API, the agent and the MCP server.

Every function reads with the read-only engine, inside `_read`.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date

from pglast import parse_sql
from pglast.parser import ParseError
from pglast.visitors import Visitor
from sqlalchemy import Connection, Engine, create_engine, func, select

from procurex.config import Settings
from procurex.db import (
    SCHEMA,
    AnomalyScore,
    Base,
    Department,
    Item,
    POLine,
    PurchaseOrder,
    Supplier,
)

MAX_ROWS = 500
# A long, deeply nested statement overflows the parser's stack and kills the process.
MAX_SQL_CHARS = 5_000
TIMEOUT_MS = 5_000

TABLES = {t.name: t for t in Base.metadata.sorted_tables if t.schema == SCHEMA}
_LINE_TOTAL = func.sum(POLine.quantity * POLine.unit_price)

# The guard is default deny: anything not listed here is rejected.
# Nodes with extra rules are not listed; each has its own visit_ method in _Guard.
ALLOWED_NODES = set(
    """RawStmt ResTarget ColumnRef A_Star A_Const String Integer Float Boolean BitString
    A_Expr BoolExpr NullTest BooleanTest WindowDef SortBy GroupingSet TypeCast CaseExpr
    CaseWhen CoalesceExpr MinMaxExpr SubLink RangeSubselect JoinExpr Alias WithClause
    A_ArrayExpr RowExpr""".split()  # noqa: SIM905
)
# No functions that change settings, touch files or the server, or build huge values.
ALLOWED_FUNCTIONS = set(
    """count sum avg min max round abs ceil ceiling floor trunc mod power sqrt ln log
    exp sign width_bucket stddev stddev_samp stddev_pop variance percentile_cont
    percentile_disc mode corr row_number rank dense_rank percent_rank cume_dist ntile
    lag lead first_value last_value string_agg array_agg bool_and bool_or every
    date_trunc date_part extract to_char age make_date now timezone lower upper length
    btrim ltrim rtrim substring substr concat concat_ws replace split_part left right
    strpos position like_escape""".split()  # noqa: SIM905
)
# Notably no reg* types: casting to them looks up the system catalogs.
ALLOWED_TYPES = set(
    """int2 int4 int8 numeric float4 float8 text varchar bpchar bool date time
    timestamp timestamptz interval""".split()  # noqa: SIM905
)


class SQLNotAllowed(ValueError):
    """The statement did not pass the guard; the message says why."""


def _check_name(parts: tuple, allowed: set[str], kind: str) -> None:
    """A function or type name, bare or qualified with pg_catalog."""
    *schema, name = [part.sval for part in parts]
    if schema not in ([], ["pg_catalog"]) or name not in allowed:
        raise SQLNotAllowed(f"{kind} is not allowed: {'.'.join([*schema, name])}")


class _Guard(Visitor):
    """Check each node; collect tables, which can only be judged after the walk."""

    def __init__(self) -> None:
        self.tables: list[tuple[str | None, str]] = []
        self.ctes: set[str] = set()

    def visit(self, ancestors, node) -> None:
        if type(node).__name__ not in ALLOWED_NODES:
            raise SQLNotAllowed(f"not allowed in a query: {type(node).__name__}")

    def visit_SelectStmt(self, ancestors, node) -> None:
        if node.intoClause or node.lockingClause:
            raise SQLNotAllowed("SELECT INTO and row locks are not allowed")

    def visit_FuncCall(self, ancestors, node) -> None:
        _check_name(node.funcname, ALLOWED_FUNCTIONS, "function")

    def visit_TypeName(self, ancestors, node) -> None:
        _check_name(node.names, ALLOWED_TYPES, "type")

    def visit_CommonTableExpr(self, ancestors, node) -> None:
        self.ctes.add(node.ctename)

    def visit_RangeVar(self, ancestors, node) -> None:
        self.tables.append((node.schemaname, node.relname))


def _table_allowed(schema: str | None, table: str, ctes: set[str]) -> bool:
    if schema:
        return schema == SCHEMA and table in TABLES
    # pg_catalog is always searched first, so a CTE name must not excuse a pg_
    # relation used outside that CTE's scope. Any other unknown name can only
    # resolve inside our own schema (the role's search_path).
    return not table.startswith("pg_") and (table in TABLES or table in ctes)


def check_sql(sql: str) -> None:
    """Raise SQLNotAllowed unless `sql` is a single SELECT over allowed tables."""
    if len(sql) > MAX_SQL_CHARS:
        raise SQLNotAllowed(f"SQL is longer than {MAX_SQL_CHARS} characters")
    try:
        statements = parse_sql(sql)
    except ParseError as error:
        raise SQLNotAllowed(f"invalid SQL: {error}") from error
    if len(statements) != 1 or type(statements[0].stmt).__name__ != "SelectStmt":
        raise SQLNotAllowed("exactly one SELECT statement is allowed")

    guard = _Guard()
    guard(statements)
    for schema, table in guard.tables:
        if not _table_allowed(schema, table, guard.ctes):
            name = f"{schema}.{table}" if schema else table
            raise SQLNotAllowed(f"table is not allowed: {name}")


def readonly_engine() -> Engine:
    return create_engine(Settings().readonly_database_url)


@contextmanager
def _read(engine: Engine, timeout_ms: int = TIMEOUT_MS) -> Iterator[Connection]:
    """A read-only transaction with a time limit; it is always rolled back."""
    with engine.connect() as conn:
        # Set here too: a role default can be changed by an earlier session.
        conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        conn.exec_driver_sql(f"SET LOCAL statement_timeout = {int(timeout_ms)}")
        yield conn


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list]
    truncated: bool  # more rows existed than were returned


def _result(conn: Connection, statement, max_rows: int) -> QueryResult:
    # A server-side cursor, so the rows over the limit never leave the database.
    options = {"stream_results": True, "max_row_buffer": max_rows + 1}
    if isinstance(statement, str):
        # no_parameters: "%" and ":" in the SQL are not placeholders.
        result = conn.exec_driver_sql(
            statement, execution_options=options | {"no_parameters": True}
        )
    else:
        result = conn.execute(statement, execution_options=options)
    rows = [list(row) for row in result.fetchmany(max_rows + 1)]
    columns = list(result.keys())
    result.close()
    return QueryResult(columns, rows[:max_rows], len(rows) > max_rows)


def list_schema() -> dict[str, list[dict[str, str]]]:
    """The tables a query may use, from the models, with their foreign keys."""
    schema = {}
    for name, table in TABLES.items():
        schema[name] = []
        for column in table.columns:
            described = {"name": column.name, "type": str(column.type)}
            for key in column.foreign_keys:
                described["references"] = f"{key.column.table.name}.{key.column.name}"
            schema[name].append(described)
    return schema


def run_query(
    engine: Engine, sql: str, max_rows: int = MAX_ROWS, timeout_ms: int = TIMEOUT_MS
) -> QueryResult:
    """Run untrusted SQL. Raises SQLNotAllowed, or DBAPIError from the database."""
    check_sql(sql)
    with _read(engine, timeout_ms) as conn:
        return _result(conn, sql, max_rows)


def get_anomalies(
    engine: Engine, limit: int = 50, model_version: str | None = None
) -> QueryResult:
    """Flagged purchase orders, highest score first; truncated if more are flagged."""
    limit = max(0, min(limit, MAX_ROWS))
    # shortcut: "latest" is the highest version string; record a creation time
    # if versions stop sorting that way.
    version = (
        model_version or select(func.max(AnomalyScore.model_version)).scalar_subquery()
    )
    total = (
        select(_LINE_TOTAL).where(POLine.po_id == PurchaseOrder.id).scalar_subquery()
    )
    statement = (
        select(
            PurchaseOrder.id.label("po_id"),
            PurchaseOrder.order_date,
            Supplier.name.label("supplier"),
            Department.name.label("department"),
            func.round(total, 2).label("total"),
            AnomalyScore.score,
            AnomalyScore.reasons,
            AnomalyScore.model_version,
        )
        .select_from(AnomalyScore)
        .join(PurchaseOrder)
        .join(Supplier)
        .join(Department)
        .where(AnomalyScore.is_flagged, AnomalyScore.model_version == version)
        .order_by(AnomalyScore.score.desc(), PurchaseOrder.id)
        .limit(limit + 1)
    )
    with _read(engine) as conn:
        return _result(conn, statement, limit)


def spend(
    engine: Engine,
    by: str = "supplier",
    start: date | None = None,
    end: date | None = None,
) -> QueryResult:
    """Ordered value (PO lines, not invoices) per group, both dates included."""
    groups = {
        "supplier": Supplier.name,
        "department": Department.name,
        "category": Item.category,
        "month": func.to_char(PurchaseOrder.order_date, "YYYY-MM"),
    }
    if by not in groups:
        raise ValueError(f"by must be one of: {', '.join(groups)}")
    group = groups[by].label(by)
    statement = (
        select(group, func.round(_LINE_TOTAL, 2).label("spend"))
        .select_from(POLine)
        .join(PurchaseOrder)
        .join(Supplier)
        .join(Department)
        .join(Item)
        .group_by(group)
        .order_by(group if by == "month" else _LINE_TOTAL.desc())
    )
    if start:
        statement = statement.where(PurchaseOrder.order_date >= start)
    if end:
        statement = statement.where(PurchaseOrder.order_date <= end)
    with _read(engine) as conn:
        return _result(conn, statement, MAX_ROWS)
