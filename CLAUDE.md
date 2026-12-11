# CLAUDE.md

This repository is Agno's dash rebuilt for Ixora 1.1. It holds no application code: it is manifests, context and scripts that `scripts/setup.sh` applies to a running Ixora instance with the `ixora` CLI. README.md explains what each part does for a user.

## Layout

| Path | Holds |
|---|---|
| `agents/analyst/`, `agents/engineer/` | `ixora/v3` agent manifests (`agent.yaml`) and their `instructions.md` |
| `teams/dash/` | The team manifest (`kind: Team`, coordinate mode) and the leader's instructions |
| `context/` | The curated context, one Markdown file per table or topic. The single source of truth |
| `skills/dash-context/` | `SKILL.md` (the index and the procedures). `references/` is generated from `context/` by `scripts/sync_context.sh` and ignored by git |
| `scripts/generate_data.py` | Creates and loads the six `public` tables; deterministic per seed; standard library only |
| `scripts/roles.sql` | The `dash_ro` and `dash_eng` logins and the `dash` schema; idempotent |
| `scripts/setup.sh`, `scripts/teardown.sh` | The whole setup and teardown, with the CLI |
| `compose.yaml`, `example.env` | The `dash-pg` Postgres 17 container on the instance's network |
| `evals/questions.md` | Questions to run by hand and what a passing answer does |

## Rules

- Never read or print `.env`. Passwords come only from the environment; nothing committed holds one.
- Use only keys that the Ixora manifest schemas define (`docs/schemas/agent-manifest.v3.schema.json` and `team-manifest.v3.schema.json` in the ixora repository; an instance serves the agent schema at `GET /manifests/schema`). Unknown keys are refused at apply. Copy the shape of `sources` and `tools` from an existing manifest, because the schema does not check inside them.
- Use only CLI commands and flags that exist in the ixora-cli docs or `--help`.
- Edit context in `context/` only, never in `skills/dash-context/references/`. A new context file needs a row in the index table of `SKILL.md`; `scripts/sync_context.sh` fails until it has one. The skill holds at most 64 files and 1 MiB.
- Skill references are flat file names (`table-customers.md`); agno lists only the files directly in `references/`.
- The data ends on 2025-12-31. SQL in the context and the tools anchors relative dates on the data, never on `CURRENT_DATE`.
- The generator reloads with `TRUNCATE`, never `DROP`, so the Engineer's views and the grants survive. Keep its random sequence unchanged: the same seed must give the same rows as upstream dash.
- The database grants are the security boundary. Do not describe instructions or approval steps as what stops a write.
- No model ids in the manifests: the instance default runs.

## Check a change

```bash
bash -n scripts/*.sh && shellcheck scripts/*.sh
python3 -m py_compile scripts/generate_data.py
python3 scripts/generate_data.py --sql /tmp/acme.sql.out     # writes SQL, connects to nothing
scripts/sync_context.sh
```

Validate each manifest against the schemas with `jsonschema` before you apply it, and then verify on a real instance: `scripts/setup.sh`, the questions in `evals/questions.md`, and `scripts/teardown.sh`.
