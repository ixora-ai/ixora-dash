---
name: dash-context
description: The Acme Analytics SaaS database (Postgres acme) for the dash Analyst and Engineer. Holds the meaning of every table and column, the business metrics and rules, validated SQL, and the steps to answer a data question or build a dash view. Load it before writing any SQL against acme.
---

# Acme Analytics context

This skill describes the Acme Analytics database: what each table and column means, how the company defines its metrics, the traps in the data, and queries known to be correct. Its references are the curated context. The shared file store `dash` holds what the team has learned since: saved queries under `queries/` and the Engineer's views under `views/`.

## Which reference to read

Read a reference with `get_skill_reference` and the file name below. Read only what the question needs; most questions need `metrics.md` and one or two tables.

| Read | When the question is about |
|---|---|
| `overview.md` | The dataset as a whole, its date range (2024-01-01 to 2025-12-31), the `public` and `dash` schemas, how the tables join, the plans and their prices |
| `metrics.md` | MRR, ARR, ARPA, churn rate, NRR, CLV, CSAT, usage health, and the business rules every answer follows |
| `queries.md` | Validated SQL: MRR trend, revenue trend by plan, cohort retention, at-risk customers, cancellation reasons, monthly against annual billing, and which fixed tool answers which question |
| `table-customers.md` | Customers, segments, industry, company size, country, acquisition source, signup cohorts, trial or churned status |
| `table-subscriptions.md` | Plans, MRR, seats, billing cycle, active subscriptions, cancellations and their reasons, upgrades and downgrades as rows |
| `table-plan_changes.md` | Upgrades, downgrades, cancellations as events, expansion and contraction, MRR movement |
| `table-invoices.md` | Billing, payments, failed or refunded invoices, collected revenue, the annual discount, lifetime value |
| `table-usage_metrics.md` | Product usage, API calls, active users, storage, reports, engagement, churn risk from low usage |
| `table-support_tickets.md` | Support tickets, priority, category, resolution time, satisfaction (CSAT) |

## Answer a data question (Analyst)

1. Read the references the question needs, at least `metrics.md` and the table files of the tables you will use.
2. Search what the team saved before: `search_content` in the store for a few words of the question (for example `churn` or `MRR by plan`). A file under `queries/` is a query a person confirmed; a file under `views/` describes a `dash` view. Reuse them when they fit. Then `search_learnings` for known mistakes with these tables.
3. Pick the cheapest correct source: a fixed tool when one answers the question (`queries.md` lists them), else a `dash` view, else a query against `public` with `execute_sql`.
4. Write one SELECT. Name the columns (no `SELECT *`), qualify joined columns with table aliases, add `ORDER BY` to rankings and `LIMIT 50` unless the question needs every row. Anchor relative dates on the end of the data, never on `CURRENT_DATE`.
5. Check the result before you answer. Do the numbers fit the scale in `overview.md` (about 900 customers, MRR around $250K)? Did a join multiply rows? Did a NULL drop rows you meant to keep? If the query failed or the result looks wrong, read the table reference again, fix the query and run it again. When you learn something non-obvious, such as a column trap or an error and its fix, save it with `save_learning`.
6. Answer with the insight, the numbers behind it and any caveat the rules require (sampled usage, unrated tickets, the data's end date). Show the SQL you ran.
7. Offer to save the query when it answers a question someone is likely to ask again and you wrote the SQL yourself for `execute_sql`. An answer from a fixed tool needs no saved query, because the tool is already there. Save it only after the person says the answer is right.

## Save a confirmed query (Analyst)

Write the file `queries/<slug>.md` with `write_file`, where the slug is a few lowercase words joined by hyphens, such as `queries/churn-by-company-size.md`. Search first: when a file for the same question exists, update it instead of adding a second one. Use this layout, so a later search finds it by its words:

````markdown
# <The question, as the person asked it>

Keywords: <the tables, the metric names and other words someone might search for>
Confirmed by: <the person>

```sql
<the exact SQL that produced the confirmed answer>
```

Notes: <filters that matter, caveats, what the result looked like>
````

## Build a view (Engineer)

1. Read the references for the tables involved, and `search_content` in the store under `views/` for a view that already does the job.
2. Inspect what exists: `list_views` and `list_tables` for the `dash` schema.
3. Write the statement. Create objects only in `dash`, always schema-qualified (`CREATE OR REPLACE VIEW dash.monthly_mrr AS ...`). Prefer a view to a table, because a view stays current when the data is reloaded. Never write to `public`; the login cannot, and the request is wrong if it needs to. Never drop an object unless the person asked for that object by name.
4. Explain the statement in one or two sentences, then run it with `execute_sql`. Every `execute_sql` call waits for a person to approve it, so send one statement per call and make each one count.
5. Check the view: `SELECT ... FROM dash.<name> LIMIT 5`.
6. Record it in the store with `write_file` as `views/<name>.md`: the view's name, what it is for, the tables it reads, its columns with their types and meaning, and one example query. `list_views` shows the Analyst that a view exists; this file tells it what the view means.
