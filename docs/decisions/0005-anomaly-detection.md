# 0005: Anomaly detection, rules baseline and Isolation Forest

**Context.** Flag unusual purchase orders, and check whether a model adds anything over simple rules.

**Decision.**
- Five features per order, the same for both methods: highest price / standard price, billed / total
  (each `invoice_no` once), repeated invoices, total / approval limit, and other near-limit orders to
  the same supplier and department within 3 days.
- **Time split.** The forest is fitted on orders before 2026-06-01 (18 months) and measured on the last
  6 months. It never sees labels. Its contamination (3%) is an assumed review budget, equal to the rate
  the generator injects.
- **Served flags: a rule fires or the forest isolates the order**, ranked by the forest's score. The
  rules give the reasons, because the forest has none.
- Batch job (`ml.py`, owner role). The model goes to `models/` (not in git); `anomaly_scores` keeps the
  latest run only, so a query never mixes two runs.

## Results

Seed 42, held-out period (2,508 orders).

| | Rules | Isolation Forest | Served (either) |
|---|---|---|---|
| Orders flagged | 78 | 80 | 87 |
| Precision | 1.00 | 0.89 | 0.90 |
| Recall | 1.00 | 0.91 | 1.00 |
| Average precision | 1.00 | 0.96 | 0.96 |
| Recall, inflated price | 1.00 | 1.00 | 1.00 |
| Recall, duplicate invoice | 1.00 | 1.00 | 1.00 |
| Recall, split PO | 1.00 | 1.00 | 1.00 |
| Recall, invoice exceeds PO | 1.00 | 0.65 | 1.00 |

Over data seeds 1 to 5, the forest's precision was 0.85 to 0.92 and its recall 0.86 to 0.95; recall on
invoice exceeds PO was the weak spot, 0.55 to 0.83. The rules scored 1.00 and 1.00 every time.

## Why the rules win, and what that does not mean

- We wrote both the anomalies and the rules. Each rule mirrors one injection, and the thresholds were
  chosen knowing the generator. **1.00 is not evidence that the rules detect real fraud.**
- The forest looks for rare combinations, not for the definition of an anomaly. A 10% overbilling is
  close to normal on every feature, so it is missed.
- The features already encode the rules, so this does not test whether a model can find the patterns
  from raw data.
- On this data the forest adds only false positives to the served flags. It is kept for ranking and for
  patterns no rule describes, which synthetic data cannot measure. With real data and no such benefit,
  serve the rules alone.

## Other limitations

- Flags on the first 18 months are in-sample for the forest; only the table above is held out.
- The split-order feature looks both ways in time, so this is after-the-fact review, not a check at
  the moment an order is placed.
- Nothing was tuned against the test period.
