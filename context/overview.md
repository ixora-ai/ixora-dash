---
kind: overview
name: overview
---

# Acme Analytics: dataset overview

Acme Analytics is a fictional B2B SaaS company. Its Postgres database `acme` holds two years of synthetic data, from January 2024 to December 2025. Keywords: SaaS, subscription business, MRR, churn, customers, billing, usage, support.

## Time range

The data starts on 2024-01-01 and ends on 2025-12-31. No event starts after 2025-12-31; only a few payments (`invoices.paid_at`) and ticket resolutions (`support_tickets.resolved_at`) of late-December rows fall in the first days of January 2026. A question about "this month", "last week" or "the last 30 days" therefore means the end of the data, not today's date: anchor relative periods on the latest date in the table (for example `SELECT max(metric_date) FROM usage_metrics`), and say so in the answer. A query anchored on `CURRENT_DATE` returns nothing or nonsense.

## Schemas

| Schema | Owner | What it holds | Who writes it |
|---|---|---|---|
| `public` | the company | The six source tables below, loaded by `scripts/generate_data.py` | Nobody through the agents. Both logins only read it |
| `dash` | the Engineer (login `dash_eng`) | Views and summary tables built for analysis, such as `dash.monthly_mrr` | Only the Engineer |

The Analyst reads both schemas. Look for a `dash` view before you write a long query against `public`: `search_views` finds the note the Engineer recorded for each one.

## Tables

| Table | One row per | Rows | Context document |
|---|---|---|---|
| `customers` | customer account | about 900 | `customers` |
| `subscriptions` | subscription period of a customer | about 1,000 | `subscriptions` |
| `plan_changes` | upgrade, downgrade or cancellation | about 400 | `plan_changes` |
| `invoices` | invoice | about 4,000 | `invoices` |
| `usage_metrics` | sampled day of product usage of a customer | about 24,000 | `usage_metrics` |
| `support_tickets` | support ticket | about 700 | `support_tickets` |

## How the tables join

Every table except `customers` has `customer_id`, a foreign key to `customers.id`. `invoices.subscription_id` is a foreign key to `subscriptions.id`. A customer has one or more subscriptions over time: an upgrade or downgrade closes the old subscription row and opens a new one, and `plan_changes` records each move.

```text
customers 1 ── n subscriptions 1 ── n invoices
customers 1 ── n plan_changes
customers 1 ── n usage_metrics
customers 1 ── n support_tickets
```

## Plans

| Plan | Base MRR (USD) | Seats |
|---|---|---|
| `starter` | 29 | 1 to 3 |
| `professional` | 79 | 3 to 10 |
| `business` | 199 | 10 to 50 |
| `enterprise` | 499 | 50 to 200 |

A subscription's `mrr` scales with seats and varies by about 10%, so it is rarely the base price.
