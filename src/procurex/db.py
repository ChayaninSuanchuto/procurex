from datetime import date
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Index, MetaData, Numeric, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

SCHEMA = "procurement"
EVAL_SCHEMA = "eval"  # ground truth; the agent's role has no access
MONEY = Numeric(14, 2)


class Base(DeclarativeBase):
    metadata = MetaData(
        schema=SCHEMA,
        naming_convention={
            "pk": "pk_%(table_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "ix": "ix_%(table_name)s_%(column_0_name)s",
        },
    )


class Supplier(Base):
    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    country: Mapped[str]


class Department(Base):
    __tablename__ = "departments"
    __table_args__ = (CheckConstraint("approval_limit >= 0", name="approval_limit"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)
    approval_limit: Mapped[Decimal] = mapped_column(MONEY)


class Item(Base):
    __tablename__ = "items"
    __table_args__ = (CheckConstraint("standard_price >= 0", name="standard_price"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    category: Mapped[str]
    standard_price: Mapped[Decimal] = mapped_column(MONEY)


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        Index("ix_purchase_orders_supplier_date", "supplier_id", "order_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey(Supplier.id))
    department_id: Mapped[int] = mapped_column(ForeignKey(Department.id), index=True)
    order_date: Mapped[date] = mapped_column(index=True)
    status: Mapped[str]


class POLine(Base):
    __tablename__ = "po_lines"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity"),
        CheckConstraint("unit_price >= 0", name="unit_price"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    po_id: Mapped[int] = mapped_column(ForeignKey(PurchaseOrder.id), index=True)
    item_id: Mapped[int] = mapped_column(ForeignKey(Item.id), index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    unit_price: Mapped[Decimal] = mapped_column(MONEY)


class Invoice(Base):
    __tablename__ = "invoices"
    __table_args__ = (CheckConstraint("amount >= 0", name="amount"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    po_id: Mapped[int] = mapped_column(ForeignKey(PurchaseOrder.id), index=True)
    invoice_no: Mapped[str]  # not unique: duplicate invoices are an anomaly to detect
    invoice_date: Mapped[date]
    amount: Mapped[Decimal] = mapped_column(MONEY)


class AnomalyScore(Base):
    __tablename__ = "anomaly_scores"
    __table_args__ = (
        Index("ix_anomaly_scores_version_score", "model_version", text("score DESC")),
    )

    po_id: Mapped[int] = mapped_column(ForeignKey(PurchaseOrder.id), primary_key=True)
    model_version: Mapped[str] = mapped_column(primary_key=True)
    score: Mapped[float]
    is_flagged: Mapped[bool]
    reasons: Mapped[str]


class AnomalyLabel(Base):
    __tablename__ = "anomaly_labels"
    __table_args__ = ({"schema": EVAL_SCHEMA},)

    po_id: Mapped[int] = mapped_column(ForeignKey(PurchaseOrder.id), primary_key=True)
    anomaly_type: Mapped[str] = mapped_column(primary_key=True)
