---
kind: table
name: support_tickets
---

# Table public.support_tickets

One row per customer support ticket: priority, category, status, resolution time and satisfaction rating. Keywords: support, ticket, helpdesk, priority, category, billing, technical, feature request, onboarding, resolution time, time to resolve, satisfaction, CSAT, rating, support quality, support load.

## Columns

| Column | Type | Meaning |
|---|---|---|
| `id` | SERIAL, primary key | Ticket id |
| `customer_id` | INTEGER | Foreign key to `customers.id` |
| `priority` | TEXT | `low`, `medium`, `high` or `critical`; `medium` is the most common |
| `category` | TEXT | `billing`, `technical`, `feature_request` or `onboarding` |
| `status` | TEXT | `open`, `in_progress`, `resolved` or `closed` |
| `created_at` | TIMESTAMP | When the ticket was opened, at midnight |
| `resolved_at` | TIMESTAMP | When it was resolved; NULL for `open` and `in_progress` |
| `satisfaction_score` | INTEGER | Rating 1 to 5; NULL when the customer did not rate |

## Gotchas

- `closed` means resolved and confirmed by the customer; `resolved` means resolved and not yet confirmed. Both have `resolved_at`. Count both as resolved.
- About 30% of resolved tickets have no rating. `AVG(satisfaction_score)` skips NULLs, so report how many tickets were rated next to the average.
- Resolution time: `resolved_at - created_at`, 0 to 7 days. In days: `extract(epoch FROM resolved_at - created_at) / 86400`.
- Starter customers open the most tickets in total, because there are more of them. Per customer, enterprise customers open as many or more, because they stay longer.

## Example

```sql
SELECT category,
       count(*) AS tickets,
       round(avg(extract(epoch FROM resolved_at - created_at) / 86400), 1) AS avg_resolution_days,
       round(avg(satisfaction_score), 2) AS avg_csat,
       count(satisfaction_score) AS rated
  FROM support_tickets
 WHERE resolved_at IS NOT NULL
 GROUP BY category
 ORDER BY avg_resolution_days DESC;
```
