# CLAUDE.md

This repository is Agno's dash rebuilt for Ixora 1.1. It holds no application code: it is manifests, context and scripts that `scripts/setup.sh` applies to a running Ixora instance with the `ixora` CLI. The company's data is in a local Postgres container and the agents' context, saved queries and view notes are in a local MongoDB container. README.md is the quick start, and docs/how-it-works.md explains what each part does for a user.

## Layout

| Path | Holds |
|---|---|
| `agents/analyst/`, `agents/engineer/` | `ixora/v3` agent manifests (`agent.md`), with the instructions as the body |
| `teams/dash/` | The team manifest (`team.md`, `kind: Team`, coordinate mode), with the leader's instructions as the body |
| `context/` | The curated context, one Markdown file per table or topic, each with `kind` and `name` front matter. The single source of truth; `scripts/load_context.py` loads it into MongoDB |
| `skills/dash-workflow/` | `SKILL.md`: the steps the agents follow and which MongoDB tool to use for what. It holds no context |
| `scripts/generate_data.py` | Creates and loads the six `public` tables; deterministic per seed; standard library only |
| `scripts/roles.sql` | The `dash_ro` and `dash_eng` logins and the `dash` schema; idempotent |
| `scripts/mongo_logins.js` | The MongoDB logins `dash_ctx_ro` and `dash_ctx_rw` and the role `dash_ctx_writer`; idempotent |
| `scripts/load_context.py` | Upserts `context/*.md` into `dash.context` by name, deletes the documents of removed files, and creates the indexes of `context`, `queries` and `views`; standard library only |
| `scripts/mongo_exec.sh` | Runs JavaScript from stdin with `mongosh` in the `dash-mongo` container, as root |
| `scripts/setup.sh`, `scripts/teardown.sh` | The whole setup and teardown, with the CLI |
| `compose.yaml`, `example.env` | The `dash-pg` Postgres 17 and `dash-mongo` MongoDB 8 containers on the instance's network |
| `evals/questions.md` | Questions to run by hand and what a passing answer does |

## Rules

- Never read or print `.env`. Passwords come only from the environment; nothing committed holds one.
- Use only keys that the Ixora manifest schemas define (`docs/schemas/agent-manifest.v3.schema.json` and `team-manifest.v3.schema.json` in the ixora repository; an instance serves the agent schema at `GET /manifests/schema`). Unknown keys are refused at apply. Copy the shape of `sources` and `tools` from an existing manifest, because the schema does not check inside them.
- Use only CLI commands and flags that exist in the ixora-cli docs or `--help`.
- Edit context in `context/` only; the MongoDB collection `context` is generated from it. A context file starts with front matter that sets `kind` (table, metric, rule, overview or query) and a unique `name`; a table file needs a `## Columns` table, which becomes the document's `columns` array.
- The MongoDB tools are written in each manifest; Toolbox ships no prebuilt MongoDB tools. Searches are `mongodb-aggregate` with `readOnly: true` (`$match` on `$text`, `$sort` on `textScore`, `$limit`, `$project`), because `mongodb-find` ignores `sortPayload`. Saves are `mongodb-update-one` with `upsert: true` and `confirm: true`, because `mongodb-insert-one` takes only one free-form JSON `data` parameter. A parameter name may appear in only one of a tool's parameter lists. Tool names are unique across an agent's sources.
- The MongoDB passwords go into the connection URI as they are, so they hold only URL-safe characters; `setup.sh` refuses others.
- The data ends on 2025-12-31. SQL in the context and the tools anchors relative dates on the data, never on `CURRENT_DATE`.
- The generator reloads with `TRUNCATE`, never `DROP`, so the Engineer's views and the grants survive. Keep its random sequence unchanged: the same seed must give the same rows as upstream dash.
- The database grants are the security boundary: the Postgres grants in `scripts/roles.sql` and the MongoDB role in `scripts/mongo_logins.js`. Ixora sets no read-only default on a MongoDB source. Do not describe instructions or approval steps as what stops a write.
- No model ids in the manifests: the instance default runs.

## Check a change

```bash
bash -n scripts/*.sh && shellcheck scripts/*.sh
python3 -m py_compile scripts/generate_data.py scripts/load_context.py
python3 scripts/generate_data.py --sql /tmp/acme.sql.out     # writes SQL, connects to nothing
python3 scripts/load_context.py --js - >/dev/null             # parses context/, connects to nothing
node --check scripts/mongo_logins.js
```

Validate each manifest against the schemas with `jsonschema` before you apply it, and then verify on a real instance: `scripts/setup.sh`, the questions in `evals/questions.md`, and `scripts/teardown.sh`.
