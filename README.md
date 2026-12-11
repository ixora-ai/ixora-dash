# ixora-dash

ixora-dash is [Agno's dash](https://github.com/agno-agi/dash), a self-learning data team, rebuilt for [Ixora](https://github.com/ixora-ai/ixora). It is not an application. It is a set of files that you apply to a running Ixora instance with the `ixora` CLI: two agent manifests, a team manifest, the context the agents read, a skill, and scripts that create and load a Postgres database.

The team answers questions about Acme Analytics, a fictional B2B SaaS company with two years of synthetic data on customers, subscriptions, plan changes, invoices, product usage and support tickets. A leader routes each question to one of two members:

- The **Analyst** (`dash-analyst`) answers data questions with SQL. It reads the curated context first, looks for a query the team saved before, writes and checks its own SQL, and explains what the numbers mean. When a person confirms an answer is right, it saves the query so that the next question like it starts from a known-good query.
- The **Engineer** (`dash-engineer`) builds views and summary tables in the `dash` schema, such as monthly MRR by plan or a customer health score, so that the Analyst answers recurring questions faster. A person approves each SQL statement it runs, and it records each view it builds for the Analyst.

The leader (`dash`) has no tools of its own. It decides which member answers, splits a broad question into parts, and combines the answers.

## What you need

- An Ixora 1.1 instance that you can reach, with a model provider configured.
- The `ixora` CLI, signed in to that instance.
- Docker or Podman with compose, on the machine that runs the instance. The database container joins the instance's compose network.
- Python 3.10 or later, to generate the data. The generator uses only the standard library.
- A clone of this repository. Run every command below from its root.

## Set it up

1. Copy `example.env` to `.env` and choose three passwords: one for the database superuser and one for each of the two logins the agents use. `.env` is ignored by git.

   ```bash
   cp example.env .env
   ```

2. If your Ixora instance does not run from the release compose file, find its network with `docker network ls` and set `IXORA_NETWORK` in `.env`. The release compose file names it `ixora_default`. To use Podman, set `COMPOSE="podman compose"`.

3. Run the setup script:

   ```bash
   scripts/setup.sh
   ```

The script prints each step as it runs it. It starts the Postgres container `dash-pg`, loads the data, creates the logins `dash_ro` and `dash_eng`, stores a connection for each on the instance, pushes the `dash-context` skill, applies the two agents and then applies the team. These are the CLI commands it runs:

```bash
ixora connections add dash_ro --type postgres --database-url postgres://dash_ro@dash-pg:5432/acme --password-stdin
ixora connections add dash_eng --type postgres --database-url postgres://dash_eng@dash-pg:5432/acme --access read_write --password-stdin
ixora agents skills push skills/dash-context
ixora agents apply agents/analyst --yes
ixora agents apply agents/engineer --yes
ixora teams apply teams/dash
```

When a connection already exists, the script sends its password again with `ixora connections update <name> --password-stdin` instead of adding it. The connections are personal connections of the person who runs the script. `--yes` lends them to the agents, so that everyone who may run the agents runs them on these connections. To target an instance other than your default one, set `IXORA="ixora -i <instance>"` before you run the script.

You can run `scripts/setup.sh` again at any time. It reloads the data, sends the passwords from `.env` again, and applies the manifests; an unchanged manifest applies as `unchanged`.

## Ask questions

```bash
ixora teams run dash 'What is our current MRR?'
ixora teams run dash 'Which plan has the highest churn rate?'
ixora teams run dash 'Show me revenue trends by plan over the last 6 months'
ixora teams run dash 'Which customers are at risk of churning?'
ixora teams run dash 'Create a view for monthly MRR by plan'
```

The data ends on 2025-12-31, so the agents read "the last 6 months" as July to December 2025 and say so.

The last question goes to the Engineer. Its `CREATE VIEW` statement pauses the run until a person approves it, and the CLI prints the `ixora teams continue` command that approves or rejects it. You can also run either agent on its own, for example `ixora agents run dash-analyst 'What is our ARPA by plan?'`.

`evals/questions.md` lists more questions, including the ones that should be refused, with what a correct answer does.

## How the agents know the data

The agents do not use a vector knowledge base for the context. What they know about the data is plain Markdown in `context/`, one file per topic:

| File | Holds |
|---|---|
| `overview.md` | The company, the date range, the `public` and `dash` schemas, how the tables join, the plans |
| `metrics.md` | The definition of each metric (MRR, churn rate, NRR, CLV, CSAT and others) and the business rules |
| `queries.md` | Validated queries for common questions, and which fixed tool answers which question |
| `table-<name>.md` | One file per table: its columns, their types and meaning, the values they take, and the traps |

`context/` is the only place to edit this knowledge. `scripts/sync_context.sh` copies it into `skills/dash-context/references/`, and the skill carries it to the instance. The skill's `SKILL.md` holds an index that tells the agent which file to read for which kind of question, and the steps the agents follow: read the context, search saved queries, write the SQL, check the result, and offer to save it. Both agents load the skill before they write SQL and read a reference by its file name.

Ixora 1.1 has no command that uploads files into an agent's file store from outside a run, which is why the context travels as a skill. An upload command is the intended later path; the context would then live in the file store, where the agents could search it by content as well.

The Analyst also has six fixed SQL tools for the most common metrics (`current_mrr`, `mrr_by_plan`, `churn_rate_by_plan`, `mrr_movements`, `revenue_by_source`, `support_quality`), and `execute_sql` with the list tools for everything else.

## How the team learns

The two agents share a file store named `dash` on the instance. Two kinds of files accumulate there:

- `queries/<slug>.md`: a question, the SQL that answered it and notes. The Analyst writes one only after a person confirms that its answer is right.
- `views/<name>.md`: a view or table the Engineer built, with its columns and an example query.

Before either agent writes new SQL, it searches the store with `search_content`, which matches text in the files. So a question that resembles a saved one starts from the confirmed query, and the Analyst learns what each `dash` view means. Browse the store with the CLI:

```bash
ixora filesystems files shared/dash
ixora filesystems read shared/dash queries/churn-by-company-size.md
```

Both agents also run with `learning: shared`. When an agent fixes an error or finds a trap in the data, it saves a learning to the instance's shared base, which both agents search. Ixora's learning system stores these learnings with vector search; it is separate from the context. `ixora learnings knowledge` lists what the agents saved, and `ixora learnings list --type entity_memory` lists the facts they recorded about tables and columns.

## What stops a write

The database logins are the boundary, not the instructions and not the manifests:

| Login | Used by | May |
|---|---|---|
| `dash_ro` | The Analyst, connection `dash_ro` | `SELECT` on every table and view in `public` and `dash` |
| `dash_eng` | The Engineer, connection `dash_eng` | Own the `dash` schema and everything in it; `SELECT` on `public` |

`scripts/roles.sql` sets these grants. Neither login can change the company's data in `public`, whatever SQL a model writes. The Engineer's `execute_sql` also pauses for a person's approval, and the Analyst's connection sets Postgres' read-only session default. Both are second checks: SQL can turn the session default off, and a person can approve a bad statement.

## Change the context or the data

To change what the agents know, edit the files in `context/`. A new file must also get a line in the index table of `skills/dash-context/SKILL.md`; `scripts/sync_context.sh` refuses to run until it has one. Then push the skill and apply everything again, because an agent pins the skill version it was applied with, and the team pins the agent versions:

```bash
scripts/sync_context.sh
ixora agents skills push skills/dash-context
ixora agents apply agents/analyst --yes
ixora agents apply agents/engineer --yes
ixora teams apply teams/dash
```

Running `scripts/setup.sh` again does the same and reloads the data as well.

To reload the data, run the generator again. It empties and refills the six tables in one transaction and leaves the `dash` schema, its views and the grants in place. With another seed you get another company of the same shape:

```bash
python3 scripts/generate_data.py --seed 7 --sql - |
  docker compose exec -T dash-pg psql -X -q -v ON_ERROR_STOP=1 -U postgres -d acme -f -
```

To use your own Postgres server instead of the container, create a database, then run the generator and `scripts/roles.sql` against it with `psql` on your path. The generator takes the connection from `--host`, `--port`, `--dbname` and `--user`, or from the `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER` and `PGPASSWORD` variables. Then add the two connections with that server's address in `--database-url`.

```bash
python3 scripts/generate_data.py --host db.example.com --dbname acme --user admin
psql -X -h db.example.com -d acme -U admin -f scripts/roles.sql   # reads DASH_RO_PASSWORD and DASH_ENG_PASSWORD
```

## Remove it

```bash
scripts/teardown.sh
```

The script deletes the team, the two agents, the skill and the two connections, then stops the container and deletes its volume. Ixora archives agents and teams rather than erasing them, so their ids stay reserved; `scripts/setup.sh` restores them before it applies again.

## Limits

- Every `execute_sql` call of the Engineer pauses for approval, including the `SELECT` it runs to check a view. Its list tools and the skill references do not pause, so it explores with those first.
- The pause depends on the agent's approval mode. When an admin sets the instance default, or the Engineer's own mode, to `bypass` (`ixora agents set-approval`), its statements run without a pause, and only the `dash_eng` grants limit them.
- The agents find the curated context by file name through the skill's index, not by searching its content. Only the file store is searched by content.
- The file store and the learnings stay on the instance after `scripts/teardown.sh`. No agent tool or CLI command deletes a stored file or a saved learned-knowledge entry; an admin can delete an entity fact with `ixora learnings delete <learning_id>`.
- The store `dash` and the shared learning base are instance-wide. Another agent that names the store `dash`, or uses `learning: shared`, reads and writes the same files and learnings.
- After you apply an agent again, apply the team again too. Until then the team runs the member versions it pinned, or refuses to run with `409 sources_changed` when an agent's tools changed.
- The data is synthetic and ends on 2025-12-31. It has the shape of a SaaS business and no real customers.

## License

Apache-2.0. See [LICENSE](LICENSE).
