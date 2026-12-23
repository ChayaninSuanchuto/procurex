from datetime import date

import pandas as pd
import pytest
from alembic import command
from sqlalchemy import create_engine

from procurex import ml, services
from procurex.config import Settings
from procurex.data import generate, load


@pytest.fixture(scope="module")
def data():
    return generate(seed=1, n_pos=2000)


def test_billing_counts_each_invoice_number_once():
    tables = {
        "purchase_orders": pd.DataFrame(
            [
                {
                    "id": 1,
                    "supplier_id": 1,
                    "department_id": 1,
                    "order_date": date(2025, 1, 1),
                }
            ]
        ),
        "po_lines": pd.DataFrame(
            [{"po_id": 1, "item_id": 1, "quantity": 10, "unit_price": 100.0}]
        ),
        "items": pd.DataFrame([{"id": 1, "standard_price": 100.0}]),
        "departments": pd.DataFrame([{"id": 1, "approval_limit": 500_000.0}]),
        "invoices": pd.DataFrame(
            [{"po_id": 1, "invoice_no": "A", "amount": 1000.0}] * 2
        ),
    }
    features = ml.build_features(tables)
    assert features.loc[1, "billed_ratio"] == 1.0
    assert features.loc[1, "duplicate_invoices"] == 1
    assert ml.rule_reasons(features)[1] == "duplicate invoice number"


def test_model_is_fitted_on_the_past_only(data):
    features = ml.build_features(data)
    future = features["order_date"] >= ml.TEST_START
    changed = features.copy()
    changed.loc[future, ml.FEATURES] *= 100
    before = ml.train(features).score_samples(features[ml.FEATURES])
    after = ml.train(changed).score_samples(features[ml.FEATURES])
    assert (before == after).all()


def test_rules_and_served_flags_find_the_injected_anomalies(data):
    features = ml.build_features(data)
    report = ml.evaluate(ml.train(features), features, data["anomaly_labels"])
    assert report.loc["recall", "rules"] == 1
    assert report.loc["recall", "served"] == 1
    # Loose floor: catches a broken feature, not a small change in the forest.
    assert report.loc["recall", "isolation_forest"] > 0.7


def test_job_saves_scores_that_get_anomalies_serves(
    alembic_config, data, tmp_path, monkeypatch
):
    command.upgrade(alembic_config, "head")
    owner = create_engine(Settings().owner_database_url)
    load(owner, data)
    monkeypatch.setattr(ml, "MODEL_PATH", tmp_path / "model.joblib")
    ml.main()
    ml.main()  # a rerun replaces the scores

    reader = services.readonly_engine()
    top = services.get_anomalies(reader, limit=5)
    assert len(top.rows) == 5 and top.truncated
    count = services.run_query(reader, "SELECT count(*) FROM anomaly_scores")
    assert count.rows == [[len(data["purchase_orders"])]]
    assert ml.MODEL_PATH.exists()
    owner.dispose()
    reader.dispose()
    command.downgrade(alembic_config, "base")
