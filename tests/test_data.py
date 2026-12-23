"""Generator and cleaning need no database; only the load test does."""

import pytest
from alembic import command
from pandas.testing import assert_frame_equal
from sqlalchemy import create_engine, text

from procurex.config import Settings
from procurex.data import ANOMALY_TYPES, add_dirt, clean, generate, load


@pytest.fixture(scope="module")
def data():
    return generate(seed=1, n_pos=2_000)


def _po_totals(data):
    lines = data["po_lines"]
    return (
        (lines["quantity"] * lines["unit_price"]).round(2).groupby(lines["po_id"]).sum()
    )


def _labelled(data, anomaly_type):
    labels = data["anomaly_labels"]
    return set(labels.loc[labels["anomaly_type"] == anomaly_type, "po_id"])


def test_same_seed_gives_same_data(data):
    again = generate(seed=1, n_pos=2_000)
    for name in data:
        assert_frame_equal(data[name], again[name])
    assert not data["po_lines"].equals(generate(seed=2, n_pos=2_000)["po_lines"])


def test_size_period_and_anomaly_rate():
    data = generate()
    orders = data["purchase_orders"]
    assert len(orders) == 10_000
    months = {(d.year, d.month) for d in orders["order_date"]}
    assert len(months) == 24
    assert data["anomaly_labels"]["po_id"].nunique() == 300
    assert set(data["anomaly_labels"]["anomaly_type"]) == set(ANOMALY_TYPES)


def test_inflated_price_is_far_above_standard(data):
    lines = data["po_lines"].merge(
        data["items"][["id", "standard_price"]].rename(columns={"id": "item_id"})
    )
    ratio = (
        (lines["unit_price"] / lines["standard_price"]).groupby(lines["po_id"]).max()
    )
    assert set(ratio[ratio > 1.4].index) == _labelled(data, "inflated_price")


def test_duplicate_invoice_repeats_number_and_amount(data):
    invoices = data["invoices"]
    repeated = invoices[invoices.duplicated(["invoice_no", "amount"])]
    assert set(repeated["po_id"]) == _labelled(data, "duplicate_invoice")


def test_split_pos_are_below_the_limit_but_above_it_together(data):
    orders = data["purchase_orders"].set_index("id")
    limits = data["departments"].set_index("id")["approval_limit"]
    split = orders.loc[sorted(_labelled(data, "split_po"))].assign(
        total=_po_totals(data)
    )
    limit = split["department_id"].map(limits)
    assert (split["total"] < limit).all()
    assert (split["total"] > limit * 0.85).all()
    for _, group in split.groupby(["department_id", "supplier_id"]):
        assert len(group) >= 2
        assert group["total"].sum() > limits[group["department_id"].iloc[0]]


def test_invoiced_amount_exceeds_po_total(data):
    billed = data["invoices"].drop_duplicates("invoice_no").groupby("po_id")["amount"]
    over = billed.sum().round(2) - _po_totals(data)
    assert set(over[over > 1].index) == _labelled(data, "invoice_exceeds_po")


def test_cleaning_removes_all_dirt_and_says_why(data):
    cleaned, report = clean(add_dirt(data, seed=1))
    for name, frame in cleaned.items():
        assert_frame_equal(frame, data[name], check_dtype=False)
    assert set(report["action"]) == {"fixed", "rejected"}
    assert {
        "duplicate id",
        "no valid lines",
        "unknown po_id",
        "unknown supplier_id",
        "unknown item_id",
        "negative amount",
        "quantity is not positive",
        "missing or invalid unit_price",
        "missing or invalid order_date",
        "missing or invalid invoice_no",
        "reformatted order_date",
    } <= set(report["reason"])


def test_reload_does_not_duplicate(alembic_config, data):
    command.upgrade(alembic_config, "head")
    engine = create_engine(Settings().owner_database_url)
    tables = (
        "procurement.purchase_orders",
        "procurement.invoices",
        "eval.anomaly_labels",
    )

    def counts():
        with engine.connect() as conn:
            return [conn.scalar(text(f"SELECT count(*) FROM {t}")) for t in tables]

    load(engine, data)
    first = counts()
    load(engine, data)
    assert counts() == first
    assert first == [len(data[t.split(".")[1]]) for t in tables]
    engine.dispose()
