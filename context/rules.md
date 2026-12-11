---
kind: rule
name: rules
---

# Business rules and how to write answers

The rules every answer about Acme Analytics follows, and how to write the answer. Keywords: rule, business rule, MRR, active subscriptions, annual billing, discount, invoice, churn, NRR, usage sampling, CSAT, unrated tickets, date range, relative dates, answer format.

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
