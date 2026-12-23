"""Generate synthetic procurement data, clean it and load it.

Run with: uv run python -m procurex.data --seed 42
"""

import argparse
from datetime import date, datetime, timedelta
from random import Random

import pandas as pd
from sqlalchemy import Engine, create_engine, insert, text

from procurex.config import Settings
from procurex.db import (
    AnomalyLabel,
    Department,
    Invoice,
    Item,
    POLine,
    PurchaseOrder,
    Supplier,
)

# Fixed dates: data must not depend on the day it is generated.
FIRST_DAY = date(2024, 12, 1)
DAYS = 730  # 24 months
ANOMALY_RATE = 0.03
ANOMALY_TYPES = (
    "inflated_price",
    "duplicate_invoice",
    "split_po",
    "invoice_exceeds_po",
)

MODELS = (Supplier, Department, Item, PurchaseOrder, POLine, Invoice, AnomalyLabel)

Tables = dict[str, pd.DataFrame]


def _reference_data(rng: Random) -> Tables:
    suppliers = [
        {
            "id": i,
            "name": f"Supplier {i:03d}",
            "country": rng.choices(("TH", "CN", "JP", "SG"), (85, 7, 5, 3))[0],
        }
        for i in range(1, 201)
    ]
    limits = {
        "IT": 500_000,
        "Operations": 500_000,
        "Facilities": 300_000,
        "Marketing": 300_000,
        "Finance": 200_000,
        "HR": 200_000,
        "Legal": 200_000,
        "R&D": 400_000,
    }
    departments = [
        {"id": i, "name": name, "approval_limit": float(limit)}
        for i, (name, limit) in enumerate(limits.items(), 1)
    ]
    categories = ("IT equipment", "Office supplies", "Furniture", "Services", "MRO")
    items = []
    for i in range(1, 151):
        category = categories[i % len(categories)]
        # Below 5% of the smallest limit, so a split PO can get close to any limit.
        price = round(rng.uniform(50, 9_000), 2)
        items.append(
            {
                "id": i,
                "name": f"{category} item {i:03d}",
                "category": category,
                "standard_price": price,
            }
        )
    return {
        "suppliers": pd.DataFrame(suppliers),
        "departments": pd.DataFrame(departments),
        "items": pd.DataFrame(items),
    }


def generate(seed: int = 42, n_pos: int = 10_000) -> Tables:
    """Clean data with injected anomalies; `anomaly_labels` is the ground truth."""
    rng = Random(seed)
    tables = _reference_data(rng)
    items = tables["items"].to_dict("records")
    limits = dict(
        zip(tables["departments"]["id"], tables["departments"]["approval_limit"])
    )

    def price_of(item: dict) -> float:
        # A few honest urgent orders cost more, so price alone is not proof.
        high = 1.30 if rng.random() < 0.03 else 1.08
        return round(item["standard_price"] * rng.uniform(0.92, high), 2)

    def new_po(label: str | None = None, **fixed) -> dict:
        po = {
            "supplier_id": rng.randint(1, len(tables["suppliers"])),
            "department_id": rng.randint(1, len(limits)),
            "order_date": FIRST_DAY + timedelta(rng.randrange(DAYS)),
            "status": rng.choice(("approved", "received", "closed")),
            "label": label,
        } | fixed
        po["lines"] = []
        for item in rng.sample(items, rng.randint(1, 4)):
            price = price_of(item)
            quantity = max(1, int(rng.uniform(1_000, 60_000) / price))
            po["lines"].append((item["id"], quantity, price))
        return po

    def near_limit_po(label: str | None = None, **fixed) -> dict:
        po = new_po(label, **fixed)
        item = rng.choice(items)
        price = item["standard_price"]
        quantity = int(limits[po["department_id"]] * rng.uniform(0.90, 0.99) / price)
        po["lines"] = [(item["id"], quantity, price)]
        return po

    per_type = round(n_pos * ANOMALY_RATE / len(ANOMALY_TYPES))
    if per_type < 2:
        raise ValueError("n_pos is too small to contain every anomaly type")
    pos = [
        new_po(label)
        for label in ANOMALY_TYPES
        if label != "split_po"
        for _ in range(per_type)
    ]

    left = per_type
    while left:
        size = left if left <= 3 else 2 if left == 4 else rng.choice((2, 3))
        left -= size
        first = near_limit_po("split_po")
        pos.append(first)
        for _ in range(size - 1):
            day = first["order_date"] + timedelta(rng.randrange(4))
            pos.append(
                near_limit_po(
                    "split_po",
                    supplier_id=first["supplier_id"],
                    department_id=first["department_id"],
                    order_date=min(day, FIRST_DAY + timedelta(DAYS - 1)),
                )
            )

    # Honest large orders just below the limit, so one such PO is not proof either.
    pos += [near_limit_po() for _ in range(n_pos // 100)]
    pos += [new_po() for _ in range(n_pos - len(pos))]
    # Ids follow time, so anomalies cannot be told apart by id.
    pos.sort(key=lambda po: po["order_date"])

    orders, lines, invoices, labels = [], [], [], []
    for po_id, po in enumerate(pos, 1):
        label = po.pop("label")
        po_lines = po.pop("lines")
        orders.append({"id": po_id, **po})
        if label:
            labels.append({"po_id": po_id, "anomaly_type": label})
        if label == "inflated_price":
            i = rng.randrange(len(po_lines))
            item_id, quantity, _ = po_lines[i]
            standard = items[item_id - 1]["standard_price"]
            po_lines[i] = (item_id, quantity, round(standard * rng.uniform(1.5, 3), 2))

        for item_id, quantity, price in po_lines:
            lines.append(
                {
                    "id": len(lines) + 1,
                    "po_id": po_id,
                    "item_id": item_id,
                    "quantity": quantity,
                    "unit_price": price,
                }
            )
        total = round(sum(round(q * p, 2) for _, q, p in po_lines), 2)

        amounts = [total]
        if label == "invoice_exceeds_po":
            amounts = [round(total * rng.uniform(1.1, 1.5), 2)]
        elif label is None and rng.random() < 0.10:  # honest partial billing
            part = round(total * rng.uniform(0.3, 0.7), 2)
            amounts = [part, round(total - part, 2)]
        for amount in amounts:
            number = len(invoices) + 1
            invoices.append(
                {
                    "id": number,
                    "po_id": po_id,
                    "invoice_no": f"INV-{po['supplier_id']:03d}-{number:06d}",
                    "invoice_date": po["order_date"] + timedelta(rng.randint(3, 30)),
                    "amount": amount,
                }
            )
        if label == "duplicate_invoice":
            original = invoices[-1]
            invoices.append(
                original
                | {
                    "id": len(invoices) + 1,
                    "invoice_date": original["invoice_date"]
                    + timedelta(rng.randint(1, 20)),
                }
            )

    return tables | {
        "purchase_orders": pd.DataFrame(orders),
        "po_lines": pd.DataFrame(lines),
        "invoices": pd.DataFrame(invoices),
        "anomaly_labels": pd.DataFrame(labels),
    }


def add_dirt(tables: Tables, seed: int = 42) -> Tables:
    """Make raw input: fixable noise on real rows, plus extra rows that are junk.

    Junk is only ever added, so cleaning the result must give `tables` back.
    """
    rng = Random(f"dirt-{seed}")
    raw = {name: frame.astype(object) for name, frame in tables.items()}

    def mess_up(table: str, column: str, change) -> None:
        frame = raw[table]
        rows = rng.sample(list(frame.index), max(1, len(frame) // 50))
        frame.loc[rows, column] = frame.loc[rows, column].map(change)

    mess_up("suppliers", "name", lambda v: f"  {v} ")
    mess_up("purchase_orders", "status", lambda v: f"{v.upper()} ")
    mess_up("purchase_orders", "order_date", lambda v: v.strftime("%d/%m/%Y"))
    mess_up("po_lines", "unit_price", lambda v: f"{v:,.2f}")
    mess_up("invoices", "amount", lambda v: f"{v:,.2f}")

    def add_junk(table: str, *changes: dict) -> None:
        frame = raw[table]
        count = max(1, len(frame) // 500)
        next_id = max(tables[table]["id"]) + 1
        junk = []
        for change in changes:
            for row in rng.sample(frame.to_dict("records"), count):
                junk.append(row | {"id": next_id} | change)
                next_id += 1
        exact_copies = rng.sample(frame.to_dict("records"), count)
        raw[table] = pd.concat(
            [frame, pd.DataFrame(junk + exact_copies, dtype=object)],
            ignore_index=True,
        )

    add_junk(
        "purchase_orders",
        {"supplier_id": 999_999},
        {"order_date": "not a date"},
        {},  # a valid header that has no lines
    )
    add_junk(
        "po_lines",
        {"quantity": -5},
        {"unit_price": None},
        {"item_id": 999_999},
        {"po_id": 999_999},
    )
    add_junk("invoices", {"amount": -100.0}, {"invoice_no": "  "}, {"po_id": 999_999})
    return raw


def _parse_date(value) -> date | None:
    if isinstance(value, date):
        return value
    for pattern in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(str(value).strip(), pattern).date()
        except ValueError:
            pass
    return None


def _parse_text(value) -> str | None:
    return (value.strip() or None) if isinstance(value, str) else None


def _parse_number(column: pd.Series) -> pd.Series:
    plain = column.map(lambda v: v.replace(",", "") if isinstance(v, str) else v)
    return pd.to_numeric(plain, errors="coerce")


# Column kinds and foreign keys, in an order where parents come first.
COLUMNS = {
    "suppliers": {"id": "int", "name": "text", "country": "text"},
    "departments": {"id": "int", "name": "text", "approval_limit": "money"},
    "items": {
        "id": "int",
        "name": "text",
        "category": "text",
        "standard_price": "money",
    },
    "purchase_orders": {
        "id": "int",
        "supplier_id": "int",
        "department_id": "int",
        "order_date": "date",
        "status": "text",
    },
    "po_lines": {
        "id": "int",
        "po_id": "int",
        "item_id": "int",
        "quantity": "quantity",
        "unit_price": "money",
    },
    "invoices": {
        "id": "int",
        "po_id": "int",
        "invoice_no": "text",
        "invoice_date": "date",
        "amount": "money",
    },
}
FOREIGN_KEYS = {
    "purchase_orders": {
        "supplier_id": "suppliers",
        "department_id": "departments",
    },
    "po_lines": {"po_id": "purchase_orders", "item_id": "items"},
    "invoices": {"po_id": "purchase_orders"},
}


def clean(raw: Tables) -> tuple[Tables, pd.DataFrame]:
    """Return loadable tables and a report of every row that was fixed or rejected."""
    cleaned: Tables = {}
    report: list[pd.DataFrame] = []

    def note(table: str, ids: pd.Series, action: str, reason: str) -> None:
        report.append(
            pd.DataFrame(
                {"table": table, "row_id": ids, "action": action, "reason": reason}
            )
        )

    def reject(table: str, frame: pd.DataFrame, bad: pd.Series, reason: str):
        note(table, frame.loc[bad, "id"], "rejected", reason)
        return frame[~bad]

    for table, columns in COLUMNS.items():
        original = raw[table].reset_index(drop=True)
        frame = original.copy()
        for column, kind in columns.items():
            if kind == "text":
                frame[column] = original[column].map(_parse_text)
                if column == "status":
                    frame[column] = frame[column].str.lower()
                fixed = frame[column].notna() & (frame[column] != original[column])
            else:
                if kind == "date":
                    frame[column] = original[column].map(_parse_date)
                else:
                    frame[column] = _parse_number(original[column])
                was_text = original[column].map(lambda v: isinstance(v, str))
                fixed = frame[column].notna() & was_text
            note(table, original.loc[fixed, "id"], "fixed", f"reformatted {column}")

        for column, kind in columns.items():
            frame = reject(
                table, frame, frame[column].isna(), f"missing or invalid {column}"
            )
            if kind == "money":
                frame = reject(table, frame, frame[column] < 0, f"negative {column}")
            if kind == "quantity":
                frame = reject(
                    table, frame, frame[column] <= 0, f"{column} is not positive"
                )
        frame = reject(table, frame, frame["id"].duplicated(), "duplicate id")
        for column, parent in FOREIGN_KEYS.get(table, {}).items():
            unknown = ~frame[column].isin(cleaned[parent]["id"])
            frame = reject(table, frame, unknown, f"unknown {column}")

        integers = [c for c, kind in columns.items() if kind == "int"]
        cleaned[table] = frame.astype(dict.fromkeys(integers, "int64")).reset_index(
            drop=True
        )

    orders = cleaned["purchase_orders"]
    empty = ~orders["id"].isin(cleaned["po_lines"]["po_id"])
    cleaned["purchase_orders"] = reject(
        "purchase_orders", orders, empty, "no valid lines"
    ).reset_index(drop=True)
    invoices = cleaned["invoices"]
    orphan = ~invoices["po_id"].isin(cleaned["purchase_orders"]["id"])
    cleaned["invoices"] = reject(
        "invoices", invoices, orphan, "unknown po_id"
    ).reset_index(drop=True)

    return cleaned, pd.concat(report, ignore_index=True)


def load(engine: Engine, tables: Tables) -> None:
    """Replace all data in one transaction, so a reload cannot duplicate rows.

    Also empties anomaly_scores: scores of the old data would be wrong.
    """
    names = ", ".join(model.__table__.fullname for model in MODELS)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {names} CASCADE"))
        for model in MODELS:
            # shortcut: explicit ids leave the sequences behind; call setval
            # if anything other than this loader ever inserts rows.
            conn.execute(insert(model), tables[model.__tablename__].to_dict("records"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--pos", type=int, default=10_000, help="purchase orders")
    args = parser.parse_args()

    truth = generate(args.seed, args.pos)
    cleaned, report = clean(add_dirt(truth, args.seed))
    cleaned["anomaly_labels"] = truth["anomaly_labels"]

    engine = create_engine(Settings().owner_database_url)
    load(engine, cleaned)
    engine.dispose()

    print("Loaded rows:")
    for name, frame in cleaned.items():
        print(f"  {name}: {len(frame)}")
    print("Anomalous POs:")
    print(truth["anomaly_labels"]["anomaly_type"].value_counts().to_string())
    print("Dirty rows:")
    print(report.groupby(["table", "action", "reason"]).size().to_string())


if __name__ == "__main__":
    main()
