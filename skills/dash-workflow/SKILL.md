---
name: dash-workflow
description: The steps the dash Analyst and Engineer follow on the Acme Analytics database (Postgres acme) - find the context in MongoDB first, look for a saved query or view, write and check the SQL, and save what a person confirmed. Load it before writing any SQL against acme.
---

# How dash answers and builds

The curated context of the Acme Analytics database lives in the MongoDB database `dash`, not in this skill. Three collections hold it, and each has a search tool:

| Collection | Holds | Search | Read in full |
|---|---|---|---|
| `context` | One document per topic, written by people: each table (its columns, their meaning and its traps), the metric definitions, the business rules, the dataset overview and validated queries | `search_context` | `get_context` |
| `queries` | Queries a person confirmed as right, saved by the Analyst | `search_saved_queries` | the search returns the whole entry |
| `views` | Notes on the views and tables the Engineer built in the `dash` schema | `search_views` | the search returns the whole entry |

Each search takes a few words and returns the best matches, highest score first. It matches words and their stems (churn finds churned), not meaning, so search with the words the data uses: table names, column names, metric names. `search_context` returns the start of each document; read the ones you need with `get_context` and the document's name. The table documents are named after their table (`customers`, `subscriptions`, `plan_changes`, `invoices`, `usage_metrics`, `support_tickets`), and `overview`, `metrics`, `rules` and `queries` hold the rest.

## Answer a data question (Analyst)

1. Find the context. Run `search_context` with the words of the question, then `get_context` for the documents it needs: at least `rules` and `metrics`, and the document of each table you will query.
2. Search what the team saved before: `search_saved_queries` with a few words of the question, and `search_views` for a `dash` view that already computes it. Reuse them when they fit. Then `search_learnings` for known mistakes with these tables.
3. Pick the cheapest correct source: a fixed tool when one answers the question (the `queries` document lists them), else a `dash` view, else a query against `public` with `execute_sql`.
4. Write one SELECT. Name the columns (no `SELECT *`), qualify joined columns with table aliases, add `ORDER BY` to rankings and `LIMIT 50` unless the question needs every row. Anchor relative dates on the end of the data, never on `CURRENT_DATE`.
5. Check the result before you answer. Do the numbers fit the scale in `overview` (about 900 customers, MRR around $250K)? Did a join multiply rows? Did a NULL drop rows you meant to keep? If the query failed or the result looks wrong, read the table's document again, fix the query and run it again. When you learn something non-obvious, such as a column trap or an error and its fix, save it with `save_learning`.
6. Answer with the insight, the numbers behind it and any caveat the rules require (sampled usage, unrated tickets, the data's end date). Show the SQL you ran.
7. Offer to save the query when it answers a question someone is likely to ask again and you wrote the SQL yourself for `execute_sql`. An answer from a fixed tool needs no saved query, because the tool is already there.

## Save a confirmed query (Analyst)

Save only after the person says the answer is right. Call `save_validated_query` with:

- `question`: the question as the person asked it. A saved query with exactly this question is replaced, so reuse the wording of a match from `search_saved_queries` when you correct one.
- `sql`: the exact SQL that produced the confirmed answer.
- `notes`: the tables and metric names someone might search for, the filters that matter, the caveats, and what the result looked like. Later searches match these words.

The call pauses until a person approves it. Tell the person that it is waiting.

## Build a view (Engineer)

1. Find the context: `search_context` and `get_context` for the tables involved, and `rules` and `metrics` for the definitions. Run `search_views` for a view that already does the job.
2. Inspect what exists: `list_views` and `list_tables` for the `dash` schema.
3. Write the statement. Create objects only in `dash`, always schema-qualified (`CREATE OR REPLACE VIEW dash.monthly_mrr AS ...`). Prefer a view to a table, because a view stays current when the data is reloaded. Never write to `public`; the login cannot, and the request is wrong if it needs to. Never drop an object unless the person asked for that object by name.
4. Explain the statement in one or two sentences, then run it with `execute_sql`. Every `execute_sql` call waits for a person to approve it, so send one statement per call and make each one count.
5. Check the view: `SELECT ... FROM dash.<name> LIMIT 5`.
6. Record it with `record_view`: `name` is the schema-qualified name, `sql` the statement that created it, and `purpose` what it answers, the tables it reads, its columns with their types and meaning, and one example query. A note with the same name is replaced. `list_views` shows the Analyst that a view exists; the note tells it what the view means. The call pauses for approval too.
