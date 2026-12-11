---
kind: metric
name: metrics
---

# Business metrics

How Acme Analytics defines its metrics. The rules every answer follows are in the context document `rules`. Keywords: metric, KPI, definition, MRR, monthly recurring revenue, ARR, churn rate, net revenue retention, NRR, customer lifetime value, CLV, LTV, ARPA, average revenue per account, CSAT, satisfaction, health score, acquisition source, business health.

## Metrics

| Metric | Definition | How to compute it | Fixed tool |
|---|---|---|---|
| MRR (monthly recurring revenue) | Recurring revenue per month from all active subscriptions | `SUM(mrr) FROM subscriptions WHERE status = 'active'` | `current_mrr`, `mrr_by_plan` |
| ARR | Annual run rate | MRR × 12 | |
| ARPA (average revenue per account) | Average MRR of an active subscription | `AVG(mrr) FROM subscriptions WHERE status = 'active'` | `mrr_by_plan` (per plan) |
| Churn rate | Share of subscriptions cancelled | Lifetime: cancelled ÷ all subscriptions, by plan. Monthly: subscriptions cancelled in a month ÷ subscriptions active at the start of that month | `churn_rate_by_plan` (lifetime) |
| Net revenue retention (NRR) | Revenue kept from existing customers, with expansion and contraction | (starting MRR + expansion − contraction − churned MRR) ÷ starting MRR × 100, from `plan_changes` | `mrr_movements` (the monthly parts) |
| Customer lifetime value (CLV) | Revenue a customer paid over its life | `SUM(amount) FROM invoices WHERE status = 'paid'`, by customer | |
| Revenue by acquisition source | MRR contribution of each channel | `SUM(mrr)` of active subscriptions, grouped by `customers.source` | `revenue_by_source` |
| CSAT (support satisfaction) | Average rating of resolved tickets | `AVG(satisfaction_score) WHERE resolved_at IS NOT NULL` | `support_quality` |
| Usage health | How much a customer uses the product against its plan | Average of `api_calls` and `active_users` per customer over a recent window, compared with other customers on the same plan | |
