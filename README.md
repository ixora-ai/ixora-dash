<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/dash-banner-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/dash-banner-light.svg">
  <img src="assets/dash-banner-light.svg" alt="ixora dash: a self-learning data team on ixora" width="100%">
</picture>

# ixora-dash

ixora-dash is [Agno's dash](https://github.com/agno-agi/dash), a self-learning data team, rebuilt for [Ixora](https://github.com/ixora-ai/ixora). It is not an application. It is a set of files that you apply to a running Ixora instance with the `ixora` CLI: two agent manifests, a team manifest, the context the agents read, a skill, and scripts that create and load two databases, Postgres for the company's data and MongoDB for the team's context.

Everything runs locally in containers: your Ixora instance, the Postgres container `dash-pg` and the MongoDB container `dash-mongo`, all on one compose network. The only call that leaves your machine goes to the model, which means the chat model the instance runs and, when the agents save or search learnings, its embedding model (see [How the team learns](#how-the-team-learns)). The context search needs no embedding model. With a local model provider, nothing leaves the machine.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/dash-architecture-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/dash-architecture-light.svg">
  <img src="assets/dash-architecture-light.svg" alt="A question goes to the dash leader, which routes it to the Analyst or the Engineer. Both read company data in Postgres and context in MongoDB." width="100%">
</picture>

The team answers questions about Acme Analytics, a fictional B2B SaaS company with two years of synthetic data on customers, subscriptions, plan changes, invoices, product usage and support tickets. A leader routes each question to one of two members:

- The **Analyst** (`dash-analyst`) answers data questions with SQL. It searches the curated context first, looks for a query the team saved before, writes and checks its own SQL, and explains what the numbers mean. When a person confirms an answer is right, it saves the query so that the next question like it starts from a known-good query.
- The **Engineer** (`dash-engineer`) builds views and summary tables in the `dash` schema, such as monthly MRR by plan or a customer health score, so that the Analyst answers recurring questions faster. A person approves each SQL statement it runs, and it records a note on each view it builds for the Analyst.

The leader (`dash`) has no tools of its own. It decides which member answers, splits a broad question into parts, and combines the answers.

## What you need

- An Ixora 1.1 instance that you can reach, with a model provider configured. If you do not have one, [set up Ixora](#set-up-ixora) first.
- The `ixora` CLI, signed in to that instance.
- Docker or Podman with compose, on the machine that runs the instance. The two database containers join the instance's compose network.
- Python 3.10 or later, which runs the data generator and the context loader. Both use only the standard library, and the loader runs `mongosh` inside the MongoDB container, so the host needs no MongoDB tools.
- A clone of this repository. Run every command below from its root.

## Set up Ixora

Dash needs a running Ixora instance. The quickest way to get one on your machine is to paste this prompt into a coding agent, such as Claude Code, IBM Bob or Cursor:

```text
Set up Ixora on this machine. Download
https://github.com/ixora-ai/ixora/releases/latest/download/setup.md
with curl, read the whole file, and follow it exactly.
```

The agent installs the `ixora` CLI, downloads the latest release into `~/ixora` and starts the instance. It then gives you the commands that create the admin user and sign the CLI in, so you type the admin password yourself. The [installation guide](https://ixora-docs.mintlify.app/home/installation) covers the other ways to install.

After that, store a key for a model provider, because the agents need a model to run. The [quickstart](https://ixora-docs.mintlify.app/home/quickstart) shows how to choose a model.

```bash
ixora models providers add anthropic
```

## Set up Dash

1. Copy `example.env` to `.env` and choose six passwords: for each database, one for its superuser and one for each of the two logins the agents use. Use only letters, digits and `-._~` in the two MongoDB login passwords, because the connections carry them inside a MongoDB URI. `.env` is ignored by git.

   ```bash
   cp example.env .env
   ```

2. If your Ixora instance does not run from the release compose file, find its network with `docker network ls` and set `IXORA_NETWORK` in `.env`. The release compose file names it `ixora_default`. To use Podman, set `COMPOSE="podman compose"`.

3. Run the setup script:

   ```bash
   scripts/setup.sh
   ```

The script prints each step as it runs it. It starts the containers `dash-pg` and `dash-mongo`, loads the data, creates the Postgres logins `dash_ro` and `dash_eng` and the MongoDB logins `dash_ctx_ro` and `dash_ctx_rw`, loads `context/` into MongoDB, stores a connection for each login on the instance, pushes the `dash-workflow` skill, applies the two agents and then applies the team. These are the CLI commands it runs:

```bash
ixora connections add dash_ro --type postgres --database-url postgres://dash_ro@dash-pg:5432/acme --password-stdin
ixora connections add dash_eng --type postgres --database-url postgres://dash_eng@dash-pg:5432/acme --access read_write --password-stdin
ixora connections add dash_ctx_ro --type mongodb --set uri='mongodb://dash_ctx_ro:${PASSWORD}@dash-mongo:27017/dash' --password-stdin
ixora connections add dash_ctx_rw --type mongodb --set uri='mongodb://dash_ctx_rw:${PASSWORD}@dash-mongo:27017/dash' --access read_write --password-stdin
ixora agents skills push skills/dash-workflow
ixora agents apply agents/analyst --yes
ixora agents apply agents/engineer --yes
ixora teams apply teams/dash
```

The MongoDB URI holds the reference `${PASSWORD}`, not the password: the CLI sends the value from `--password-stdin`, and the instance keeps it in its vault and puts it into the URI only when it starts the agent's MongoDB tools. When a connection already exists, the script sends its password again with `ixora connections update <name> --password-stdin` instead of adding it. The connections are personal connections of the person who runs the script. `--yes` lends them to the agents, so that everyone who may run the agents runs them on these connections. To target an instance other than your default one, set `IXORA="ixora -i <instance>"` before you run the script.

You can run `scripts/setup.sh` again at any time. It reloads the data and the context, sends the passwords from `.env` again, and applies the manifests; an unchanged manifest applies as `unchanged`. The queries and view notes the agents saved stay in MongoDB.

## Ask questions

```bash
ixora teams run dash 'What is our current MRR?'
ixora teams run dash 'Which plan has the highest churn rate?'
ixora teams run dash 'Show me revenue trends by plan over the last 6 months'
ixora teams run dash 'Which customers are at risk of churning?'
ixora teams run dash 'Create a view for monthly MRR by plan'
```

The data ends on 2025-12-31, so the agents read "the last 6 months" as July to December 2025 and say so.

The last question goes to the Engineer. Its `CREATE VIEW` statement pauses the run until a person approves it, and so does the note it then records on the view; the CLI prints the `ixora teams continue` command that approves or rejects each one. You can also run either agent on its own, for example `ixora agents run dash-analyst 'What is our ARPA by plan?'`.

`evals/questions.md` lists more questions, including the ones that should be refused, with what a correct answer does.

## How the agents know the data

What the agents know about the data is Markdown that people write in `context/`, one file per topic. `scripts/load_context.py` loads each file as one document into the collection `context` of the MongoDB database `dash`:

| File | Kind | Name | Holds |
|---|---|---|---|
| `overview.md` | `overview` | `overview` | The company, the date range, the `public` and `dash` schemas, how the tables join, the plans |
| `metrics.md` | `metric` | `metrics` | The definition of each metric (MRR, churn rate, NRR, CLV, CSAT and others) |
| `rules.md` | `rule` | `rules` | The business rules every answer follows, and how to write an answer |
| `queries.md` | `query` | `queries` | Validated queries for common questions, and which fixed tool answers which question |
| `table-<name>.md` | `table` | `<name>` | One file per table: its columns, their types and meaning, the values they take, and the traps |

Each file starts with front matter that gives its kind and its name, the key the loader upserts by:

```markdown
---
kind: table
name: customers
---

# Table public.customers
```

A document holds the kind, the name, the title (the first `#` heading), the Markdown body and the file name; a table's document also holds a `columns` array with the name, type and meaning of each column, read from the file's `## Columns` table. A text index over the title, the name and the body lets the agents search by words. MongoDB matches words and their stems, ranks the matches by its text score, and needs no embedding model and no chunking.

Each agent has these tools on the MongoDB database, written in its manifest:

| Tool | Does |
|---|---|
| `search_context` | Text search over `context`: the five best matches, with their kind, name, title and the first 400 characters |
| `get_context` | One context document in full, by its name |
| `search_saved_queries` | Text search over the queries the Analyst saved |
| `search_views` | Text search over the notes the Engineer recorded for its views |
| `save_validated_query` | The Analyst only: save a confirmed query. Pauses for approval |
| `record_view` | The Engineer only: record a note on a view it built. Pauses for approval |

The `dash-workflow` skill holds the steps both agents follow: search the context, look for a saved query or view, write the SQL, check the result, and offer to save it.

The Analyst also has six fixed SQL tools for the most common metrics (`current_mrr`, `mrr_by_plan`, `churn_rate_by_plan`, `mrr_movements`, `revenue_by_source`, `support_quality`), and `execute_sql` with the list tools for everything else.

## How the team learns

The team's memory is two more collections in the MongoDB database `dash`:

- `queries`: a question, the SQL that answered it, notes, and when it was saved. The Analyst saves one with `save_validated_query` only after a person confirms that its answer is right, and a person approves the save. A saved query with the same question is replaced.
- `views`: a view or table the Engineer built, with its SQL, what it is for, its columns and an example query, and when it was recorded. A note with the same name is replaced.

Before either agent writes new SQL, it searches both. So a question that resembles a saved one starts from the confirmed query, and the Analyst learns what each `dash` view means. To read what the agents saved, call a search tool directly:

```bash
ixora agents call dash-analyst search_saved_queries -p text='churn company size'
ixora agents call dash-analyst search_views -p text='monthly mrr'
```

Both agents also run with `learning: shared`. When an agent fixes an error or finds a trap in the data, it saves a learning to the instance's shared base, which both agents search. Ixora's learning system stores these learnings with vector search, through the embedding model the instance is configured with; it is separate from the context. `ixora learnings knowledge` lists what the agents saved, and `ixora learnings list --type entity_memory` lists the facts they recorded about tables and columns.

## What stops a write

The database logins are the boundary, not the instructions and not the manifests:

| Login | Database | Connection, used by | May |
|---|---|---|---|
| `dash_ro` | Postgres `acme` | `dash_ro`, the Analyst | `SELECT` on every table and view in `public` and `dash` |
| `dash_eng` | Postgres `acme` | `dash_eng`, the Engineer | Own the `dash` schema and everything in it; `SELECT` on `public` |
| `dash_ctx_ro` | MongoDB `dash` | `dash_ctx_ro`, the search and read tools of both agents | Read every collection of `dash` |
| `dash_ctx_rw` | MongoDB `dash` | `dash_ctx_rw`, the save tools of both agents | Read `context`; read, add and change documents in `queries` and `views` |

`scripts/roles.sql` sets the Postgres grants. Neither Postgres login can change the company's data in `public`, whatever SQL a model writes. The Engineer's `execute_sql` also pauses for a person's approval, and the Analyst's connection sets Postgres' read-only session default. Both are second checks: SQL can turn the session default off, and a person can approve a bad statement.

`scripts/mongo_logins.js` creates the MongoDB logins. `dash_ctx_rw` has the custom role `dash_ctx_writer`, which grants the find, insert and update actions on `queries` and `views` and only find on `context`, so no agent tool can change the context, delete a document, drop a collection or change an index. Each agent reaches MongoDB through two sources, `context` on `dash_ctx_ro` and `context_rw` on `dash_ctx_rw`, and only the save tool runs on `context_rw`. Ixora sets no read-only session default for MongoDB, so these grants are the only limit there; the approval step on the save tools is a second check.

## Change the context or the data

To change what the agents know, edit the files in `context/` and load them again:

```bash
python3 scripts/load_context.py
```

The script upserts each file's document by its name and deletes the documents of files that are gone, so `context/` stays the source of truth. A new file needs front matter with its kind and a name no other file uses. The agents read the new context on their next search, without an apply. `python3 scripts/load_context.py --js -` prints the mongosh program the script runs, and connects to nothing.

To change the procedure, edit `skills/dash-workflow/SKILL.md`, then push the skill and apply everything again, because an agent pins the skill version it was applied with, and the team pins the agent versions:

```bash
ixora agents skills push skills/dash-workflow
ixora agents apply agents/analyst --yes
ixora agents apply agents/engineer --yes
ixora teams apply teams/dash
```

Running `scripts/setup.sh` again does the same and reloads the data and the context as well.

To reload the data, run the generator again. It empties and refills the six tables in one transaction and leaves the `dash` schema, its views and the grants in place. With another seed you get another company of the same shape:

```bash
python3 scripts/generate_data.py --seed 7 --sql - |
  docker compose exec -T dash-pg psql -X -q -v ON_ERROR_STOP=1 -U postgres -d acme -f -
```

To use your own Postgres server instead of the `dash-pg` container, create a database, then run the generator and `scripts/roles.sql` against it with `psql` on your path. The generator takes the connection from `--host`, `--port`, `--dbname` and `--user`, or from the `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER` and `PGPASSWORD` variables. Then add the two Postgres connections with that server's address in `--database-url`.

```bash
python3 scripts/generate_data.py --host db.example.com --dbname acme --user admin
psql -X -h db.example.com -d acme -U admin -f scripts/roles.sql   # reads DASH_RO_PASSWORD and DASH_ENG_PASSWORD
```

## Remove it

```bash
scripts/teardown.sh
```

The script deletes the team, the two agents, the skill and the four connections, then stops both containers and deletes their volumes. That deletes the saved queries and the view notes with the rest of the MongoDB database. Ixora archives agents and teams rather than erasing them, so their ids stay reserved; `scripts/setup.sh` restores them before it applies again.

## Limits

- Every `execute_sql` call of the Engineer pauses for approval, including the `SELECT` it runs to check a view. Its list tools and the context tools do not pause, so it explores with those first.
- The pause depends on the agent's approval mode. When an admin sets the instance default, or an agent's own mode, to `bypass` (`ixora agents set-approval`), the Engineer's statements and both save tools run without a pause, and only the database grants limit them. `ixora agents call` also runs a tool at once and records no approval, so when the agent's owner or an admin calls `save_validated_query` or `record_view` that way, the save happens without a pause.
- The context search matches words and their stems, not meaning. A question worded unlike the context ("money we lose" for churned MRR) finds less; the agents search again with the data's own words.
- A saved query does not record who confirmed it, because MCP Toolbox passes no caller identity to a MongoDB tool; the save tools store only the values the model sends.
- The learnings stay on the instance after `scripts/teardown.sh`. No agent tool or CLI command deletes a saved learned-knowledge entry; an admin can delete an entity fact with `ixora learnings delete <learning_id>`. The shared learning base is instance-wide: another agent with `learning: shared` reads and writes the same learnings.
- After you apply an agent again, apply the team again too. Until then the team runs the member versions it pinned, or refuses to run with `409 sources_changed` when an agent's tools changed.
- The data is synthetic and ends on 2025-12-31. It has the shape of a SaaS business and no real customers.

## License

Apache-2.0. See [LICENSE](LICENSE).
