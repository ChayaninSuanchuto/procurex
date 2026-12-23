"""Score every purchase order for anomalies and compare a model with simple rules.

Run with: uv run python -m procurex.ml
"""

from datetime import timedelta
from pathlib import Path

import joblib
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import average_precision_score, precision_score, recall_score
from sqlalchemy import Engine, create_engine, delete, insert, select

from procurex.config import Settings
from procurex.data import ANOMALY_TYPES, DAYS, FIRST_DAY
from procurex.db import (
    AnomalyLabel,
    AnomalyScore,
    Department,
    Invoice,
    Item,
    POLine,
    PurchaseOrder,
)

# An order is flagged if a rule fires or the forest isolates it (decision 0005).
MODEL_VERSION = "rules+iforest-v1"
MODEL_PATH = Path("models") / "iforest-v1.joblib"
# The last 6 of the 24 months are held out; the model is fitted on earlier orders only.
TEST_START = pd.Timestamp(FIRST_DAY + timedelta(DAYS)) - pd.DateOffset(months=6)
# Assumed review budget: the share of orders someone has time to check.
REVIEW_SHARE = 0.03
SPLIT_DAYS = 3
NEAR_LIMIT = 0.8

FEATURES = [
    "price_ratio",  # highest unit price / standard price on the order
    "billed_ratio",  # billed (each invoice_no once) / order total
    "duplicate_invoices",  # invoices repeating an invoice_no
    "limit_ratio",  # order total / department approval limit
    "split_neighbors",  # other near-limit orders, same supplier and department
]


def read_tables(engine: Engine) -> dict[str, pd.DataFrame]:
    models = (PurchaseOrder, POLine, Item, Department, Invoice, AnomalyLabel)
    with engine.connect() as conn:
        return {m.__tablename__: pd.read_sql(select(m), conn) for m in models}


def build_features(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """One row per purchase order, indexed by po_id. Labels are not used."""
    orders = tables["purchase_orders"].set_index("id")
    orders["order_date"] = pd.to_datetime(orders["order_date"])
    lines = tables["po_lines"].merge(
        tables["items"][["id", "standard_price"]].rename(columns={"id": "item_id"}),
        on="item_id",
    )
    lines["value"] = lines["quantity"] * lines["unit_price"]
    lines["ratio"] = lines["unit_price"] / lines["standard_price"]
    per_po = lines.groupby("po_id").agg(
        total=("value", "sum"), price_ratio=("ratio", "max")
    )
    features = orders.join(per_po)

    invoices = tables["invoices"]
    once = invoices.drop_duplicates(["po_id", "invoice_no"])
    billed = once.groupby("po_id")["amount"].sum()
    features["billed_ratio"] = (
        billed.reindex(features.index, fill_value=0) / (features["total"])
    )
    repeats = invoices.groupby("po_id").size() - once.groupby("po_id").size()
    features["duplicate_invoices"] = repeats.reindex(features.index, fill_value=0)

    limits = tables["departments"].set_index("id")["approval_limit"]
    features["limit_ratio"] = features["total"] / features["department_id"].map(limits)

    # Looks both ways in time: scoring is a batch job run after the orders exist.
    near = features[features["limit_ratio"].between(NEAR_LIMIT, 1)]
    near = near.reset_index(names="po_id")[
        ["po_id", "supplier_id", "department_id", "order_date"]
    ]
    pairs = near.merge(near, on=["supplier_id", "department_id"], suffixes=("", "_b"))
    gap = (pairs["order_date"] - pairs["order_date_b"]).abs()
    pairs = pairs[(pairs["po_id"] != pairs["po_id_b"]) & (gap.dt.days <= SPLIT_DAYS)]
    features["split_neighbors"] = (
        pairs.groupby("po_id").size().reindex(features.index, fill_value=0)
    )
    return features[["order_date", *FEATURES]].rename_axis("po_id")


def rule_reasons(features: pd.DataFrame) -> pd.Series:
    """The baseline. An empty string means no rule fired."""

    def reasons(row) -> str:
        found = []
        if row.price_ratio > 1.35:
            found.append(f"unit price {row.price_ratio:.1f}x the standard price")
        if row.duplicate_invoices > 0:
            found.append("duplicate invoice number")
        if row.billed_ratio > 1.01:
            found.append(f"billed {row.billed_ratio - 1:.0%} more than the order total")
        if row.split_neighbors > 0:
            found.append(
                f"possible split order: {row.split_neighbors:.0f} other near-limit "
                f"order(s) to the same supplier within {SPLIT_DAYS} days"
            )
        return "; ".join(found)

    return pd.Series(
        [reasons(row) for row in features.itertuples()], index=features.index
    )


def train(features: pd.DataFrame) -> IsolationForest:
    """Fit on orders before TEST_START. Unsupervised: no labels."""
    past = features[features["order_date"] < TEST_START]
    model = IsolationForest(
        n_estimators=200, contamination=REVIEW_SHARE, random_state=42
    )
    return model.fit(past[FEATURES])


def score(model: IsolationForest, features: pd.DataFrame) -> pd.DataFrame:
    """Rows for anomaly_scores; the score is the forest's, higher is more unusual."""
    reasons = rule_reasons(features)
    return pd.DataFrame(
        {
            "po_id": features.index,
            "model_version": MODEL_VERSION,
            "score": -model.score_samples(features[FEATURES]),
            "is_flagged": (model.predict(features[FEATURES]) == -1)
            | (reasons != "").to_numpy(),
            # The forest gives no explanation, so the rules supply one where they can.
            "reasons": reasons.where(
                reasons != "", "unusual combination of values; no rule matched"
            ).to_numpy(),
        }
    )


def evaluate(
    model: IsolationForest, features: pd.DataFrame, labels: pd.DataFrame
) -> pd.DataFrame:
    """Baseline, model and what is served, on the held-out period only."""
    test = features.index[features["order_date"] >= TEST_START]
    truth = test.isin(labels["po_id"])
    rules = rule_reasons(features.loc[test])
    held_out = features.loc[test]
    scored = score(model, held_out).set_index("po_id")
    isolated = pd.Series(model.predict(held_out[FEATURES]) == -1, index=test)
    methods = {
        # (flagged, ranking score)
        "rules": (rules != "", rules.str.count(";") + (rules != "")),
        "isolation_forest": (isolated, scored["score"]),
        "served": (scored["is_flagged"], scored["score"]),
    }
    report = {}
    for name, (flagged, ranking) in methods.items():
        row = {
            "flagged": int(flagged.sum()),
            "precision": precision_score(truth, flagged, zero_division=0),
            "recall": recall_score(truth, flagged, zero_division=0),
            "avg_precision": average_precision_score(truth, ranking),
        }
        for kind in ANOMALY_TYPES:
            ids = labels.loc[labels["anomaly_type"] == kind, "po_id"]
            row[f"recall_{kind}"] = flagged.to_numpy()[test.isin(ids)].mean()
        report[name] = row
    return pd.DataFrame(report)


def save_scores(engine: Engine, scores: pd.DataFrame) -> None:
    """Keep one run only, so queries never mix two models' flags."""
    with engine.begin() as conn:
        conn.execute(delete(AnomalyScore))
        conn.execute(insert(AnomalyScore), scores.to_dict("records"))


def main() -> None:
    engine = create_engine(Settings().owner_database_url)
    tables = read_tables(engine)
    features = build_features(tables)
    model = train(features)
    scores = score(model, features)
    MODEL_PATH.parent.mkdir(exist_ok=True)
    joblib.dump({"model": model, "features": FEATURES}, MODEL_PATH)
    save_scores(engine, scores)
    engine.dispose()

    test = features["order_date"] >= TEST_START
    print(f"Train: {(~test).sum()} orders before {TEST_START.date()}")
    print(f"Test:  {test.sum()} orders from {TEST_START.date()}")
    report = evaluate(model, features, tables["anomaly_labels"])
    print(report.to_string(float_format="{:.2f}".format))
    print(f"Saved {MODEL_PATH} and {len(scores)} scores ({MODEL_VERSION}).")


if __name__ == "__main__":
    main()
