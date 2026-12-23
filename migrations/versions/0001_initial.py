"""Initial schema and the agent's read-only role."""

import sqlalchemy as sa
from alembic import op
from psycopg import sql
from sqlalchemy.engine import make_url

from procurex.config import Settings

revision = "0001"
down_revision = None

SCHEMA = "procurement"
EVAL_SCHEMA = "eval"
MONEY = sa.Numeric(14, 2)


def _run(statement: str, **parts) -> None:
    """DDL cannot take bind parameters, so compose it with psycopg's quoting."""
    query = sql.SQL(statement).format(**parts)
    with op.get_bind().connection.cursor() as cursor:
        cursor.execute(query)


def _agent_role() -> tuple[str, str]:
    url = make_url(Settings().readonly_database_url)
    return url.username, url.password


def upgrade() -> None:
    op.execute(f"CREATE SCHEMA {SCHEMA}")
    op.execute(f"CREATE SCHEMA {EVAL_SCHEMA}")

    op.create_table(
        "suppliers",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("country", sa.String, nullable=False),
        sa.UniqueConstraint("name", name="uq_suppliers_name"),
        schema=SCHEMA,
    )
    op.create_table(
        "departments",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("approval_limit", MONEY, nullable=False),
        sa.UniqueConstraint("name", name="uq_departments_name"),
        sa.CheckConstraint("approval_limit >= 0", name="ck_departments_approval_limit"),
        schema=SCHEMA,
    )
    op.create_table(
        "items",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String, nullable=False),
        sa.Column("category", sa.String, nullable=False),
        sa.Column("standard_price", MONEY, nullable=False),
        sa.CheckConstraint("standard_price >= 0", name="ck_items_standard_price"),
        schema=SCHEMA,
    )
    op.create_table(
        "purchase_orders",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "supplier_id",
            sa.Integer,
            sa.ForeignKey(f"{SCHEMA}.suppliers.id"),
            nullable=False,
        ),
        sa.Column(
            "department_id",
            sa.Integer,
            sa.ForeignKey(f"{SCHEMA}.departments.id"),
            nullable=False,
        ),
        sa.Column("order_date", sa.Date, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        schema=SCHEMA,
    )
    op.create_table(
        "po_lines",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "po_id",
            sa.Integer,
            sa.ForeignKey(f"{SCHEMA}.purchase_orders.id"),
            nullable=False,
        ),
        sa.Column(
            "item_id", sa.Integer, sa.ForeignKey(f"{SCHEMA}.items.id"), nullable=False
        ),
        sa.Column("quantity", sa.Numeric(12, 2), nullable=False),
        sa.Column("unit_price", MONEY, nullable=False),
        sa.CheckConstraint("quantity > 0", name="ck_po_lines_quantity"),
        sa.CheckConstraint("unit_price >= 0", name="ck_po_lines_unit_price"),
        schema=SCHEMA,
    )
    op.create_table(
        "invoices",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "po_id",
            sa.Integer,
            sa.ForeignKey(f"{SCHEMA}.purchase_orders.id"),
            nullable=False,
        ),
        sa.Column("invoice_no", sa.String, nullable=False),
        sa.Column("invoice_date", sa.Date, nullable=False),
        sa.Column("amount", MONEY, nullable=False),
        sa.CheckConstraint("amount >= 0", name="ck_invoices_amount"),
        schema=SCHEMA,
    )
    op.create_table(
        "anomaly_scores",
        sa.Column(
            "po_id",
            sa.Integer,
            sa.ForeignKey(f"{SCHEMA}.purchase_orders.id"),
            primary_key=True,
        ),
        sa.Column("model_version", sa.String, primary_key=True),
        sa.Column("score", sa.Float, nullable=False),
        sa.Column("is_flagged", sa.Boolean, nullable=False),
        sa.Column("reasons", sa.String, nullable=False),
        schema=SCHEMA,
    )
    op.create_table(
        "anomaly_labels",
        sa.Column(
            "po_id",
            sa.Integer,
            sa.ForeignKey(f"{SCHEMA}.purchase_orders.id"),
            primary_key=True,
        ),
        sa.Column("anomaly_type", sa.String, primary_key=True),
        schema=EVAL_SCHEMA,
    )

    op.create_index(
        "ix_purchase_orders_supplier_date",
        "purchase_orders",
        ["supplier_id", "order_date"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_purchase_orders_department_id",
        "purchase_orders",
        ["department_id"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_purchase_orders_order_date",
        "purchase_orders",
        ["order_date"],
        schema=SCHEMA,
    )
    op.create_index("ix_po_lines_po_id", "po_lines", ["po_id"], schema=SCHEMA)
    op.create_index("ix_po_lines_item_id", "po_lines", ["item_id"], schema=SCHEMA)
    op.create_index("ix_invoices_po_id", "invoices", ["po_id"], schema=SCHEMA)
    op.create_index(
        "ix_anomaly_scores_version_score",
        "anomaly_scores",
        ["model_version", sa.text("score DESC")],
        schema=SCHEMA,
    )

    name, password = _agent_role()
    role = sql.Identifier(name)
    schema = sql.Identifier(SCHEMA)
    # Roles belong to the whole server, so it may already exist.
    exists = op.get_bind().scalar(
        sa.text("SELECT 1 FROM pg_roles WHERE rolname = :name"), {"name": name}
    )
    if not exists:
        _run("CREATE ROLE {role}", role=role)
    _run("ALTER ROLE {role} LOGIN PASSWORD {pw}", role=role, pw=sql.Literal(password))
    _run("ALTER ROLE {role} SET default_transaction_read_only = on", role=role)
    _run("ALTER ROLE {role} SET statement_timeout = '5s'", role=role)
    _run("ALTER ROLE {role} SET search_path = {schema}", role=role, schema=schema)
    database = sql.Identifier(op.get_bind().engine.url.database)
    _run("REVOKE TEMPORARY ON DATABASE {db} FROM PUBLIC", db=database)
    _run("GRANT USAGE ON SCHEMA {schema} TO {role}", schema=schema, role=role)
    _run(
        "GRANT SELECT ON ALL TABLES IN SCHEMA {schema} TO {role}",
        schema=schema,
        role=role,
    )
    _run(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA {schema} GRANT SELECT ON TABLES TO {role}",
        schema=schema,
        role=role,
    )


def downgrade() -> None:
    name, _ = _agent_role()
    # Removes grants in this database only; the role itself may serve other databases.
    _run("DROP OWNED BY {role}", role=sql.Identifier(name))
    op.execute(f"DROP SCHEMA {EVAL_SCHEMA} CASCADE")
    op.execute(f"DROP SCHEMA {SCHEMA} CASCADE")
