---
kind: table
name: usage_metrics
---

# Table public.usage_metrics

Product usage of a customer on a sampled day: API calls, active users, storage, reports and integrations. Keywords: usage, product usage, engagement, adoption, API calls, active users, storage, reports generated, integrations, power users, dormant accounts, health score, churn risk, low usage.

## Columns

| Column | Type | Meaning |
|---|---|---|
| `id` | SERIAL, primary key | Row id |
| `customer_id` | INTEGER | Foreign key to `customers.id` |
| `metric_date` | DATE | The sampled day, 2024-02-01 to 2025-12-31 |
| `api_calls` | INTEGER | API calls that day |
| `active_users` | INTEGER | Users who signed in that day; at least 1 |
| `storage_mb` | NUMERIC(10,2) | Total storage in MB on that day (a level, not a daily increase) |
| `reports_generated` | INTEGER | Reports created that day |
| `integrations_active` | INTEGER | Active integrations, 1 to 8 |

## Gotchas

- Usage is sampled: each customer has 3 to 5 rows a month, not one a day. Use `AVG` for a typical day and say that monthly sums are estimates. Counting rows measures sampling, not activity.
- There is no usage in a customer's signup month, and none after the month the customer churned.
- `active_users` can exceed `subscriptions.seats`.
- `storage_mb` is a level: average it, never sum it over days.
- "Recent" usage means the latest weeks of the data, which ends on 2025-12-31. Anchor on `max(metric_date)`, not on `CURRENT_DATE`.
- Low usage predicts churn: customers who use the product little are about twice as likely to cancel.

## Example

```sql
SELECT customer_id,
       round(avg(api_calls)) AS avg_daily_api_calls,
       round(avg(active_users), 1) AS avg_active_users
  FROM usage_metrics
 WHERE metric_date > (SELECT max(metric_date) FROM usage_metrics) - 30
 GROUP BY customer_id
 ORDER BY avg_daily_api_calls
 LIMIT 20;
```
