---
kind: table
name: invoices
---

# Table public.invoices

One row per invoice: amount, payment status and billing period. Keywords: invoice, billing, payment, paid, failed payment, pending, refunded, collected revenue, billed revenue, cash, payment failure rate, days to pay, annual discount, customer lifetime value, CLV, LTV.

## Columns

| Column | Type | Meaning |
|---|---|---|
| `id` | SERIAL, primary key | Invoice id |
| `customer_id` | INTEGER | Foreign key to `customers.id` |
| `subscription_id` | INTEGER | Foreign key to `subscriptions.id` |
| `amount` | NUMERIC(10,2) | Amount in USD |
| `currency` | TEXT | Always `USD` |
| `status` | TEXT | `paid` (about 94%), `failed`, `pending` or `refunded` |
| `issued_at` | TIMESTAMP | When the invoice was issued, at midnight |
| `paid_at` | TIMESTAMP | When it was paid; NULL unless `status = 'paid'` |
| `period_start` | DATE | First day of the billed month |
| `period_end` | DATE | Last day of the billed month |

## Gotchas

- Monthly billing: one invoice a month with `amount = mrr`. Annual billing: one invoice a year, in the month of the signup anniversary, with `amount = mrr * 12 * 0.9` (a 10% annual discount). So summing `amount` by month spikes in anniversary months and does not equal MRR.
- Collected revenue is `SUM(amount) WHERE status = 'paid'`; billed revenue includes every status.
- Days to pay: `paid_at - issued_at`, between 0 and 5 days.
- No invoice is issued in a customer's signup month. Because annual invoices fall only on the signup anniversary, an annual customer's first invoice comes about 12 months after signup: most annual subscriptions (about 280 of 345 with the default seed) have no invoice at all, including every annual customer who signed up in 2025. Invoice totals therefore understate annual revenue; use `subscriptions.mrr` for revenue by billing cycle and say why.
- The anniversary is the customer's signup month, also for a subscription that replaced the first one after an upgrade or downgrade.

## Example

```sql
SELECT date_trunc('month', issued_at)::date AS month,
       count(*) FILTER (WHERE status = 'failed') AS failed,
       count(*) AS invoices,
       round(100.0 * count(*) FILTER (WHERE status = 'failed') / count(*), 1) AS failed_pct
  FROM invoices
 GROUP BY 1
 ORDER BY 1;
```
