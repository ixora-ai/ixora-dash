---
kind: table
name: subscriptions
---

# Table public.subscriptions

One row per subscription period of a customer: plan, MRR, seats, billing cycle and lifecycle. A customer can have several rows over time, because an upgrade or a downgrade closes the old row and opens a new one. Keywords: subscription, plan, tier, MRR, monthly recurring revenue, revenue, ARPA, seats, billing cycle, monthly, annual, active, cancelled, churn, cancellation reason, upgraded, downgraded.

## Columns

| Column | Type | Meaning |
|---|---|---|
| `id` | SERIAL, primary key | Subscription id. `invoices.subscription_id` refers to it |
| `customer_id` | INTEGER | Foreign key to `customers.id` |
| `plan` | TEXT | `starter`, `professional`, `business` or `enterprise` |
| `mrr` | NUMERIC(10,2) | Monthly recurring revenue in USD. Scales with seats and varies by about 10% |
| `seats` | INTEGER | Licensed seats |
| `billing_cycle` | TEXT | `monthly` (about 65%) or `annual` (about 35%) |
| `started_at` | TIMESTAMP | Start of the subscription, at midnight |
| `ended_at` | TIMESTAMP | End of the subscription; NULL while it is active |
| `status` | TEXT | `active`, `cancelled`, `upgraded` or `downgraded` |
| `cancellation_reason` | TEXT | NULL unless `status = 'cancelled'`: `too_expensive`, `switched_competitor`, `no_longer_needed`, `missing_features`, `poor_support` or `budget_cuts` |

## Gotchas

- Current MRR counts only `status = 'active'`. `upgraded` and `downgraded` rows are closed periods whose customer has a newer active row; counting them double-counts revenue.
- `ended_at IS NULL` and `status = 'active'` select the same rows. Use either.
- Per-customer revenue: there is at most one active row per customer, so `SUM(mrr) WHERE status = 'active'` grouped by `customer_id` is safe. Summing all rows of a customer is wrong.
- MRR at a past date: a row is active on day D when `started_at <= D` and (`ended_at IS NULL` or `ended_at > D`).
- `mrr` is monthly even for annual billing. The annual invoice is `mrr * 12 * 0.9` (see the context document `invoices`).
- Churn: `status = 'cancelled'` with `ended_at` as the churn date. `plan_changes` has the same events with `change_type = 'cancellation'`.

## Example

```sql
SELECT plan, count(*) AS active_subscriptions, sum(mrr) AS mrr
  FROM subscriptions
 WHERE status = 'active'
 GROUP BY plan
 ORDER BY mrr DESC;
```
