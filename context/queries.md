---
kind: query
name: queries
---

# Validated queries

Queries that are known to give correct answers on the Acme Analytics data. Start from one of these when a question matches, and adapt it. The queries that the Analyst runs as fixed tools are listed first by tool name; the others are run with `execute_sql`. Keywords: example query, SQL, MRR trend, revenue trend, MRR by plan, churn by plan, cohort, retention, at-risk customers, churn risk, cancellation reasons, NRR, expansion, contraction, revenue by source, support quality.

## Fixed tools

| Question | Tool |
|---|---|
| What is our MRR now? How many active subscriptions? | `current_mrr` |
| MRR, subscriptions and ARPA per plan, with each plan's share | `mrr_by_plan` |
| Which plan churns most (lifetime churn rate per plan) | `churn_rate_by_plan` |
| Expansion, contraction, churned MRR and net change per month (the parts of NRR) | `mrr_movements` |
| Which acquisition source brings the most revenue | `revenue_by_source` |
| Resolution time and satisfaction per ticket category | `support_quality` |

## monthly_mrr_trend

MRR at the start of each month, from the first subscription to the end of the data. A subscription counts in a month when it started on or before the first day and had not ended by then. Add `AND s.plan = '<plan>'` for one plan, or group by `s.plan` for a trend per plan.

```sql
WITH months AS (
  SELECT generate_series(
           (SELECT date_trunc('month', min(started_at)) FROM subscriptions),
           (SELECT date_trunc('month', max(started_at)) FROM subscriptions),
           interval '1 month')::date AS month_start
)
SELECT m.month_start, sum(s.mrr) AS mrr, count(*) AS active_subscriptions
  FROM months m
  JOIN subscriptions s
    ON s.started_at::date <= m.month_start
   AND (s.ended_at IS NULL OR s.ended_at::date > m.month_start)
 GROUP BY m.month_start
 ORDER BY m.month_start;
```

## revenue_trend_by_plan_last_6_months

The same measure per plan for the last six months of the data (July to December 2025).

```sql
WITH months AS (
  SELECT generate_series(
           (SELECT date_trunc('month', max(started_at)) FROM subscriptions) - interval '5 months',
           (SELECT date_trunc('month', max(started_at)) FROM subscriptions),
           interval '1 month')::date AS month_start
)
SELECT m.month_start, s.plan, sum(s.mrr) AS mrr
  FROM months m
  JOIN subscriptions s
    ON s.started_at::date <= m.month_start
   AND (s.ended_at IS NULL OR s.ended_at::date > m.month_start)
 GROUP BY m.month_start, s.plan
 ORDER BY m.month_start, mrr DESC;
```

## cohort_retention

Customers grouped by signup month, with how many have not churned. Trial customers count as retained.

```sql
SELECT date_trunc('month', signup_date)::date AS cohort_month,
       count(*) AS cohort_size,
       count(*) FILTER (WHERE status <> 'churned') AS retained,
       round(100.0 * count(*) FILTER (WHERE status <> 'churned') / count(*), 1) AS retention_pct
  FROM customers
 GROUP BY 1
 ORDER BY 1;
```

## at_risk_customers

Active customers with a churn signal in the last 30 days of the data: low usage, three or more tickets, or a failed payment in the last 90 days. The windows end at the latest date in each table, because the data stops on 2025-12-31.

```sql
WITH usage_avg AS (
  SELECT customer_id, avg(api_calls) AS avg_api_calls
    FROM usage_metrics
   WHERE metric_date > (SELECT max(metric_date) FROM usage_metrics) - 30
   GROUP BY customer_id
), recent_tickets AS (
  SELECT customer_id, count(*) AS tickets
    FROM support_tickets
   WHERE created_at > (SELECT max(created_at) FROM support_tickets) - interval '30 days'
   GROUP BY customer_id
), failed_payments AS (
  SELECT customer_id, count(*) AS failed
    FROM invoices
   WHERE status = 'failed'
     AND issued_at > (SELECT max(issued_at) FROM invoices) - interval '90 days'
   GROUP BY customer_id
)
SELECT c.company_name, s.plan, s.mrr,
       round(coalesce(u.avg_api_calls, 0)) AS avg_api_calls,
       coalesce(t.tickets, 0) AS recent_tickets,
       coalesce(f.failed, 0) AS failed_payments
  FROM customers c
  JOIN subscriptions s ON s.customer_id = c.id AND s.status = 'active'
  LEFT JOIN usage_avg u ON u.customer_id = c.id
  LEFT JOIN recent_tickets t ON t.customer_id = c.id
  LEFT JOIN failed_payments f ON f.customer_id = c.id
 WHERE coalesce(u.avg_api_calls, 0) < 100
    OR coalesce(t.tickets, 0) >= 3
    OR coalesce(f.failed, 0) >= 1
 ORDER BY s.mrr DESC
 LIMIT 20;
```

A customer who signed up in December 2025 has no usage yet, so it appears with 0 API calls. Leave such customers out, or say why they are listed.

## cancellation_reasons

Top cancellation reasons with the MRR lost.

```sql
SELECT cancellation_reason,
       count(*) AS cancellations,
       sum(mrr) AS lost_mrr,
       round(avg(mrr), 2) AS avg_lost_mrr
  FROM subscriptions
 WHERE status = 'cancelled'
 GROUP BY cancellation_reason
 ORDER BY lost_mrr DESC;
```

## revenue_by_billing_cycle

MRR from monthly against annual billing. Annual customers pay `mrr * 12 * 0.9` once a year, so their invoiced amount is 10% lower than 12 months of MRR. Use MRR, not invoices: the first annual invoice comes a year after signup, so most annual subscriptions have no invoice yet (see the context document `invoices`).

```sql
SELECT billing_cycle, count(*) AS subscriptions, sum(mrr) AS mrr,
       round(100.0 * sum(mrr) / sum(sum(mrr)) OVER (), 1) AS pct_of_mrr
  FROM subscriptions
 WHERE status = 'active'
 GROUP BY billing_cycle;
```
