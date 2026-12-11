---
kind: table
name: customers
---

# Table public.customers

One row per B2B customer account: company, industry, size segment, country, acquisition channel and lifecycle status. Keywords: customer, account, company, segment, industry, company size, country, geography, signup, cohort, acquisition source, channel, trial, churned.

## Columns

| Column | Type | Meaning |
|---|---|---|
| `id` | SERIAL, primary key | Customer id. Other tables refer to it as `customer_id` |
| `company_name` | TEXT | Company name, such as `NovaLabs` |
| `industry` | TEXT | `technology`, `healthcare`, `finance`, `retail` or `education` |
| `company_size` | TEXT | Segment: `startup`, `smb`, `mid_market` or `enterprise` |
| `country` | TEXT | Two-letter code: `US`, `UK`, `DE`, `CA`, `AU`, `FR` or `IN`. About 30% are `US` |
| `signup_date` | DATE | Day the account was created, 2024-01-02 to 2025-12-31. A DATE, with no time |
| `source` | TEXT | Acquisition channel: `organic`, `referral`, `paid` or `partner` |
| `status` | TEXT | `active`, `churned` or `trial` |

## Gotchas

- `company_size = 'enterprise'` is a customer segment and `subscriptions.plan = 'enterprise'` is a plan tier. They are different columns; most enterprise-size customers are on the enterprise plan, but not all.
- `status = 'trial'` customers still have an `active` subscription that counts in MRR. For revenue, use `subscriptions.status`, not `customers.status`.
- `status = 'churned'` matches a `cancelled` subscription. The cancellation reason is in `subscriptions.cancellation_reason`.
- Signup cohorts: `date_trunc('month', signup_date)::date`.

## Example

```sql
SELECT company_size, count(*) AS customers
  FROM customers
 GROUP BY company_size
 ORDER BY customers DESC;
```
