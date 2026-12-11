# Business metrics and rules

How Acme Analytics defines its metrics, and the rules every answer follows. Keywords: metric, KPI, definition, MRR, monthly recurring revenue, ARR, churn rate, net revenue retention, NRR, customer lifetime value, CLV, LTV, ARPA, average revenue per account, CSAT, satisfaction, health score, acquisition source, business health.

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

## Rules

- MRR counts only `status = 'active'` subscriptions, never `cancelled`, `upgraded` or `downgraded` rows.
- A customer can have several subscription rows; an upgrade or downgrade closes one and opens the next. For history, use `started_at` and `ended_at` ranges.
- Annual billing has a 10% discount: an annual invoice is `mrr * 12 * 0.9`. Revenue from invoices therefore differs from MRR × months. Say which one an answer uses.
- An annual customer is first invoiced about a year after signup, so most annual subscriptions have no invoice in the data. Invoice-based metrics such as CLV understate annual customers; say so when you use them.
- Compare churn by month, not over the whole history, when you compare plans or periods. The data was generated with a higher churn probability in January, but monthly cancellation counts are small, so check the counts before you call any month a spike.
- NRR above 100% means expansion outweighs contraction and churn.
- Usage is sampled 3 to 5 days a month per customer, so usage totals are estimates; prefer averages.
- About 30% of resolved tickets are unrated, so CSAT is an average over the rated ones. Say how many were rated.
- The data ends on 2025-12-31. "Current" means at the end of the data; "last month" means December 2025. Say so when the question uses a relative date.

## Writing answers

- Lead with the number and what it means, then the comparison that explains it. Naming the plan with the highest churn rate and how many times the lowest rate it is says more than a list of each plan's rate.
- Show money in USD with two decimals, or rounded to thousands for large totals ($254K).
- Name the filter you used when it changes the result, such as "active subscriptions only" or "rated tickets only".
