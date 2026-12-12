# How Dash works

This page explains what the Dash team knows about the data, how it learns, what limits its writes, and where it falls short. To get Dash running, start with the [README](../README.md).

## The team

A leader routes each question to one of two members:

- The **Analyst** (`dash-analyst`) answers data questions with SQL. It searches the curated context first, looks for a query the team saved before, writes and checks its own SQL, and explains what the numbers mean. When a person confirms an answer is right, it saves the query so that the next question like it starts from a known-good query.
- The **Engineer** (`dash-engineer`) builds views and summary tables in the `dash` schema, such as monthly MRR by plan or a customer health score, so that the Analyst answers recurring questions faster. A person approves each SQL statement it runs, and it records a note on each view it builds for the Analyst.

The leader (`dash`) has no tools of its own. It decides which member answers, splits a broad question into parts, and combines the answers.

Everything except the model runs locally in containers: your Ixora instance, the Postgres container `dash-pg` and the MongoDB container `dash-mongo`. The only calls that leave your machine go to the instance's chat model and, when the agents save or search learnings, its embedding model. With a local model provider, nothing leaves the machine.

## How the agents know the data

What the agents know about the data is Markdown that people write in `context/`, one file per topic. `scripts/load_context.py` loads each file as one document into the collection `context` of the MongoDB database `dash`:

| File | Kind | Name | Holds |
|---|---|---|---|
| `overview.md` | `overview` | `overview` | The company, the date range, the `public` and `dash` schemas, how the tables join, the plans |
| `metrics.md` | `metric` | `metrics` | The definition of each metric (MRR, churn rate, NRR, CLV, CSAT and others) |
| `rules.md` | `rule` | `rules` | The business rules every answer follows, and how to write an answer |
| `queries.md` | `query` | `queries` | Validated queries for common questions, and which fixed tool answers which question |
| `table-<name>.md` | `table` | `<name>` | One file per table: its columns, their types and meaning, the values they take, and the traps |

Each file starts with front matter that gives its kind and its name, which is the key the loader upserts by:

```markdown
---
kind: table
name: customers
---

# Table public.customers
```

A document holds the kind, the name, the title (the first `#` heading), the Markdown body and the file name. A table's document also holds a `columns` array with the name, type and meaning of each column, which the loader reads from the file's `## Columns` table. A text index over the title, the name and the body lets the agents search by words. MongoDB matches words and their stems and ranks the matches by its text score, so the context search needs no embedding model and no chunking.

Each agent has these tools on the MongoDB database, written in its manifest:

| Tool | What it does |
|---|---|
| `search_context` | Searches `context` by text and returns the five best matches, with their kind, name, title and first 400 characters |
| `get_context` | Returns one context document in full, by its name |
| `search_saved_queries` | Searches the queries the Analyst saved |
| `search_views` | Searches the notes the Engineer recorded for its views |
| `save_validated_query` | Saves a confirmed query (Analyst only). It pauses for approval |
| `record_view` | Records a note on a view the Engineer built (Engineer only). It pauses for approval |

The `dash-workflow` skill holds the steps both agents follow: search the context, look for a saved query or view, write the SQL, check the result, and offer to save it.

The Analyst also has six fixed SQL tools for the most common metrics (`current_mrr`, `mrr_by_plan`, `churn_rate_by_plan`, `mrr_movements`, `revenue_by_source`, `support_quality`), and `execute_sql` with the list tools for everything else.

## How the team learns

The team's memory is two more collections in the MongoDB database `dash`:

- `queries` holds a question, the SQL that answered it, notes, and when it was saved. The Analyst saves one with `save_validated_query` only after a person confirms that its answer is right, and a person approves the save. A saved query with the same question replaces the old one.
- `views` holds a view or table the Engineer built, with its SQL, what it is for, its columns, an example query, and when it was recorded. A note with the same name replaces the old one.

Before either agent writes new SQL, it searches both collections, so a question that resembles a saved one starts from the confirmed query, and the Analyst learns what each `dash` view means. To read what the agents saved, call a search tool directly:

```bash
ixora agents call dash-analyst search_saved_queries -p text='churn company size'
ixora agents call dash-analyst search_views -p text='monthly mrr'
```

Both agents also run with `learning: shared`. When an agent fixes an error or finds a trap in the data, it saves a learning to the instance's shared base, which both agents search. Ixora's learning system stores these learnings with vector search, through the embedding model the instance is configured with, and keeps them separate from the context. `ixora learnings knowledge` lists what the agents saved, and `ixora learnings list --type entity_memory` lists the facts they recorded about tables and columns.

## What stops a write

The database logins limit what the agents can write. The agent instructions and the manifests do not. Each login has these rights:

| Login | Database | Connection, used by | May |
|---|---|---|---|
| `dash_ro` | Postgres `acme` | `dash_ro`, the Analyst | `SELECT` on every table and view in `public` and `dash` |
| `dash_eng` | Postgres `acme` | `dash_eng`, the Engineer | Own the `dash` schema and everything in it; `SELECT` on `public` |
| `dash_ctx_ro` | MongoDB `dash` | `dash_ctx_ro`, the search and read tools of both agents | Read every collection of `dash` |
| `dash_ctx_rw` | MongoDB `dash` | `dash_ctx_rw`, the save tools of both agents | Read `context`; read, add and change documents in `queries` and `views` |

`scripts/roles.sql` sets the Postgres grants. Neither Postgres login can change the company's data in `public`, whatever SQL a model writes. The Engineer's `execute_sql` also pauses for a person's approval, and the Analyst's connection sets Postgres' read-only session default. Both are second checks, because SQL can turn the session default off and a person can approve a bad statement.

`scripts/mongo_logins.js` creates the MongoDB logins. `dash_ctx_rw` has the custom role `dash_ctx_writer`, which grants the find, insert and update actions on `queries` and `views` and only find on `context`, so no agent tool can change the context, delete a document, drop a collection or change an index. Each agent reaches MongoDB through two sources, `context` on `dash_ctx_ro` and `context_rw` on `dash_ctx_rw`, and only the save tool runs on `context_rw`. Ixora sets no read-only session default for MongoDB, so these grants are the only limit there, and the approval step on the save tools is a second check.

## Limits

- Every `execute_sql` call of the Engineer pauses for approval, including the `SELECT` it runs to check a view. Its list tools and the context tools do not pause, so it explores with those first.
- The pause depends on the agent's approval mode. When an admin sets the instance default, or an agent's own mode, to `bypass` (`ixora agents set-approval`), the Engineer's statements and both save tools run without a pause, and only the database grants limit them. `ixora agents call` also runs a tool at once and records no approval, so when the agent's owner or an admin calls `save_validated_query` or `record_view` that way, the save happens without a pause.
- The context search matches words and their stems, not meaning. A question worded unlike the context ("money we lose" for churned MRR) finds less, and the agents then search again with the data's own words.
- A saved query does not record who confirmed it, because MCP Toolbox passes no caller identity to a MongoDB tool. The save tools store only the values the model sends.
- The learnings stay on the instance after `scripts/teardown.sh`. No agent tool or CLI command deletes a saved learned-knowledge entry, but an admin can delete an entity fact with `ixora learnings delete <learning_id>`. The shared learning base is instance-wide, so another agent with `learning: shared` reads and writes the same learnings.
- After you apply an agent again, apply the team again too. Until then the team runs the member versions it pinned, or refuses to run with `409 sources_changed` when an agent's tools changed.
- The data is synthetic and ends on 2025-12-31. It has the shape of a SaaS business and no real customers.
