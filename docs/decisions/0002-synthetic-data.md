# 0002: Synthetic data, cleaning and loading

## Decisions

- **Reproducible.** One seed, `random.Random`, fixed dates (December 2024 to November 2026).
  The same seed and the same code give the same data.
- **Ground truth is separate.** Labels go to `eval.anomaly_labels`, which the agent's role cannot read.
- **Hard negatives.** Some honest POs look suspicious: urgent prices up to 30% above standard, single
  orders just below the approval limit, and invoices paid in two parts.
- **Dirt is only added or reversible.** Noise on real rows can be fixed; junk is extra rows. So
  `clean(add_dirt(data)) == data`, which one test checks.
- **Reload replaces everything.** `TRUNCATE` then insert in one transaction: no duplicates, no rows
  left over from another seed, and a failure rolls back. It also empties `anomaly_scores`.

## Anomaly types

| Type | How it is injected | Label on |
|---|---|---|
| `inflated_price` | one line at 1.5 to 3 times the standard price | that PO |
| `duplicate_invoice` | a second invoice with the same number and amount | that PO |
| `split_po` | 2 to 3 POs, same supplier and department, within 3 days, each 85-99% of the limit | every PO in the group |
| `invoice_exceeds_po` | invoice 10% to 50% above the PO total | that PO |

A duplicate invoice also makes the billed sum exceed the PO total. Rules for
`invoice_exceeds_po` should count each `invoice_no` once.

## Limitations

The patterns are made by us, so detecting them says little about real fraud.
