---
kind: table
name: plan_changes
---

# Table public.plan_changes

One row per plan change: an upgrade, a downgrade or a cancellation, with the MRR before and after. Keywords: plan change, upgrade, downgrade, cancellation, expansion, contraction, churn, MRR movement, net revenue retention, NRR, revenue waterfall, upgrade path.

## Columns

| Column | Type | Meaning |
|---|---|---|
| `id` | SERIAL, primary key | Change id |
| `customer_id` | INTEGER | Foreign key to `customers.id` |
| `previous_plan` | TEXT | Plan before the change |
| `new_plan` | TEXT | Plan after the change; NULL for a cancellation |
| `previous_mrr` | NUMERIC(10,2) | MRR before the change |
| `new_mrr` | NUMERIC(10,2) | MRR after the change; 0 for a cancellation |
| `change_type` | TEXT | `upgrade`, `downgrade` or `cancellation` |
| `changed_at` | TIMESTAMP | When the change happened, at midnight |

## Gotchas

- MRR delta is `new_mrr - previous_mrr`: positive for an upgrade, negative for a downgrade and a cancellation.
- An upgrade moves one tier up and a downgrade one tier down, but the new seats are drawn again, so a downgrade can occasionally raise MRR. Classify by `change_type`, not by the sign of the delta.
- The cancellation reason is not here. It is in `subscriptions.cancellation_reason`.
- A month's expansion is the sum of upgrade deltas; contraction is the sum of downgrade deltas; churn is `-previous_mrr` of cancellations.

## Example

```sql
SELECT previous_plan, new_plan, count(*) AS upgrades
  FROM plan_changes
 WHERE change_type = 'upgrade'
 GROUP BY previous_plan, new_plan
 ORDER BY upgrades DESC;
```
