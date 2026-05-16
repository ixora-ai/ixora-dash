# ixora-dash

A **self-learning data agent** for IBM i — ported from [`agno-dev/dash`](https://github.com/agno-agi/dash) onto Db2 for i. Two specialists (Analyst + Engineer) coordinated by a Leader answer business questions over your IBM i data and materialize reusable views/summary tables back to the system.

- **Reads** flow through the [IBM i MCP server](https://github.com/IBM/ibmi-mcp-server) as a read-only profile (`DASHMCP`).
- **Writes** go directly via `mapepire-python` as a scoped profile (`DASHENG`) that owns one library (`DASHWORK`) and has *USE-only on the source library (`DASHDATA`).
- Postgres + pgvector is kept solely for AgentOS plumbing (sessions, traces, knowledge embeddings, learning). **No business data lives in Postgres.**

Built on [Agno](https://docs.agno.com). Chat via the [AgentOS](https://os.agno.com) web UI, the terminal, or Slack.

---

## Quickstart

You need:

- An **IBM i system** reachable from the Docker network with the [mapepire daemon](https://mapepire-ibmi.github.io/) running on port 8076.
- An IBM i profile with `*SECADM` + `*ALLOBJ` for one-time provisioning (e.g. `QSECOFR` or your `*SECOFR` profile).
- **Docker** (or Podman) and **Docker Compose**.
- An **Anthropic** or **OpenAI** API key.

All scripts (provisioning, data load, knowledge seed) run **inside the container** — you don't need a local Python venv or `uv` install.

Four commands from a fresh clone to a healthy AgentOS:

```sh
# 1. Configure
cp example.env .env
# Edit .env — DB2I_HOST, IBM i admin creds (DB2I_ADMIN_USER/PASS),
# DASHENG/DASHMCP passwords, your model API key.

# 2. Start the stack (Postgres + MCP server + dash-api boot; IBM i not yet touched)
docker compose up -d

# 3. Provision IBM i + load sample data + seed knowledge — all from inside the api container
docker exec ixora-dash-api python scripts/ibmi_provision.py
docker exec ixora-dash-api python scripts/load_ibmi_data.py --drop
docker exec ixora-dash-api python scripts/load_knowledge.py
```

AgentOS is now live at **http://localhost:8001**. Connect from [os.agno.com](https://os.agno.com), or chat from the CLI:

```sh
docker exec -it ixora-dash-api python -m dash
```

> **Re-seeding:** all three scripts are safe to re-run. `ibmi_provision.py` skips objects that already exist; `load_ibmi_data.py --drop` recreates DASHDATA tables from scratch; `load_knowledge.py --recreate` rebuilds the pgvector embeddings.

---

## What the stack looks like

```
┌──────────────────────────┐
│   AgentOS web UI         │   ──> http://localhost:8001
│   (os.agno.com)          │
└────────────┬─────────────┘
             │
┌────────────┴─────────────┐
│ ixora-dash-api           │   Leader + Analyst + Engineer (Agno team)
│ FastAPI / AgentOS        │
└──┬──────────────────┬────┘
   │ pgvector         │ MCP reads          ┌──────────────────────────┐
   │ sessions/traces  │ run-sql-query etc. │ IBM i (Db2 for i)        │
   │                  ▼                    │                          │
   │     ┌──────────────────────┐          │  DASHDATA  (source)      │
   │     │ ixora-dash-mcp       │ ───────► │   *USE for DASHENG       │
   │     │ DASHMCP profile      │          │   *USE for DASHMCP       │
   │     │ access=read only     │          │                          │
   │     └──────────────────────┘          │  DASHWORK  (engineer)    │
   │                                       │   owned by DASHENG       │
   │ mapepire writes                       │   *USE for DASHMCP       │
   │ materialize_dash_artifact only        │                          │
   └─────────────────────────────────────► │                          │
                                           └──────────────────────────┘
┌──────────────────────────┐
│ ixora-dash-db            │   Postgres + pgvector — AgentOS infra only.
│ agnohq/pgvector:18       │   Sessions, traces, knowledge, learning.
└──────────────────────────┘
```

Three Docker services:

| Service | Image | Host port | Internal port |
|---|---|---|---|
| `ixora-dash-api` | locally built | `8001` | `8000` |
| `ixora-dash-db` | `agnohq/pgvector:18` | `5433` | `5432` |
| `ixora-dash-mcp` | `ghcr.io/ibm/ibmi-mcp-server:v0.5.1` | none (network-only) | `3010` |

The MCP server is deliberately **not** exposed to the host — only `dash-api` can reach it on the compose network.

---

## Architecture: read vs write split

Identical pattern to the original `dash`, except every layer is IBM i instead of Postgres schemas:

| Path | Identity | Library access | Enforced by |
|---|---|---|---|
| Analyst reads | `DASHMCP` (via MCP server) | `*USE` on DASHDATA + DASHWORK | JDBC `access=read only` **plus** IBM i object authority |
| Engineer reads | `DASHMCP` (via MCP server) | same as Analyst | same as Analyst |
| Engineer writes | `DASHENG` (via mapepire) | owns DASHWORK; `*USE` on DASHDATA | IBM i object authority **plus** the `assert_dash_write` Python guard |

Three guarantees stack:

1. **`DASHENG` cannot write to DASHDATA.** OS authority refuses it.
2. **`DASHMCP` cannot write anywhere.** OS authority + driver-level `access=read only`.
3. **`materialize_dash_artifact` rejects malformed statements** before mapepire sees them: must be a write verb, must qualify `DASHWORK.`, must not target `DASHDATA`.

The Engineer's one and only write surface is `materialize_dash_artifact(sql)`. Reads — for both agents — go through the MCP server's `run-sql-query`, `describe-table`, `list-usable-tables`, plus a small curated set of metric-specific tools (`monthly_mrr`, `churn_by_cohort`, `top_at_risk_customers`, `ticket_satisfaction_summary`, `revenue_by_industry`).

---

## Configure (`.env`)

```sh
# Model — anthropic, openai, google, groq, ollama all work via Agno's get_model
DEFAULT_MODEL_ID=anthropic:claude-sonnet-4-6
ANTHROPIC_API_KEY=sk-ant-...
OPENAI_API_KEY=sk-proj-...    # required for the pgvector embedder

# IBM i
DB2I_HOST=your-ibmi-host
DB2I_PORT=8076

# Runtime profiles (set the passwords you'll use in provisioning)
DASH_IBMI_ENG_USER=DASHENG
DASH_IBMI_ENG_PASS=your-eng-password
DASH_IBMI_MCP_USER=DASHMCP
DASH_IBMI_MCP_PASS=your-mcp-password

# Provisioning admin (only used by scripts/ibmi_provision.py)
DB2I_ADMIN_USER=QSECOFR
DB2I_ADMIN_PASS=your-admin-password
```

See `example.env` for the full annotated set.

---

## Provision IBM i (one-time)

`scripts/ibmi_provision.py` connects with the admin profile and creates:

- Library **`DASHDATA`** (source data; created with `CRTAUT(*USE)` so new objects inherit read-public).
- Library **`DASHWORK`** (engineer-managed; ownership transferred to `DASHENG`).
- Profile **`DASHENG`** with `INLMNU(*SIGNOFF)` and `LMTCPB(*YES)` — service-only, blocks interactive sign-on.
- Profile **`DASHMCP`** with the same lockdown.
- Library-level `*USE` grants for both profiles.

All CL is dispatched through `CALL QSYS2.QCMDEXC(...)` over mapepire — no 5250 terminal needed. The script is idempotent: re-running on an already-provisioned system skips `CPF2111`/`CPF2214`/`CPF22DE`/`CPF2253`.

```sh
docker exec ixora-dash-api python scripts/ibmi_provision.py
# Dry-run mode:
docker exec ixora-dash-api python scripts/ibmi_provision.py --dry-run
# Tear down (reverses provisioning):
docker exec ixora-dash-api python scripts/ibmi_provision.py --teardown
```

---

## Load sample data

`scripts/load_ibmi_data.py` regenerates `~31k` rows of synthetic SaaS data and bulk-inserts them into `DASHDATA` via batched mapepire INSERTs. Per-table `GRTOBJAUT` is issued after each `CREATE TABLE` so `DASHENG`/`DASHMCP` can read every newly-loaded file.

```sh
docker exec ixora-dash-api python scripts/load_ibmi_data.py --drop          # drop tables first
docker exec ixora-dash-api python scripts/load_ibmi_data.py --seed 99       # reproducible with a different seed
docker exec ixora-dash-api python scripts/load_ibmi_data.py --grants-only   # re-issue authorities only
```

Long SQL names (`SUBSCRIPTIONS`, `USAGE_METRICS`, `SUPPORT_TICKETS`, `PLAN_CHANGES`) are pinned to predictable IBM i system names via `FOR SYSTEM NAME` — otherwise Db2 for i auto-generates names like `SUBSC00001` that CL commands can't address reliably.

---

## Common operations

```sh
# Tail logs
docker compose logs -f ixora-dash-api
docker compose logs -f ixora-dash-mcp

# Restart everything (picks up YAML changes and code edits)
docker compose restart

# Stop the stack (data persists in the pgdata volume)
docker compose down

# Stop and wipe Postgres state (knowledge, sessions, traces)
docker compose down -v

# Reload curated knowledge after editing knowledge/*
docker exec ixora-dash-api python scripts/load_knowledge.py --recreate

# Run an ad-hoc SQL check via the ibmi CLI (host-side)
ibmi sql "SELECT COUNT(*) FROM DASHDATA.SUBSCRIPTIONS"
```

---

## Add a new curated MCP tool

Drop a YAML tool definition into `tools/dash.yaml` (or `tools/dashwork.yaml`):

```yaml
tools:
  expansion_revenue:
    source: ibmi-dashdata
    description: |
      Total expansion revenue (upgrade MRR delta) in the given window.
    statement: |
      SELECT SUM(NEW_MRR - PREVIOUS_MRR) AS EXPANSION_MRR
      FROM DASHDATA.PLAN_CHANGES
      WHERE CHANGE_TYPE = 'upgrade'
        AND CHANGED_AT >= CURRENT_DATE - :window_days DAYS
    parameters:
      - name: window_days
        type: integer
        default: 30
        min: 1
        max: 365
    responseFormat: markdown
    security:
      readOnly: true
```

`YAML_AUTO_RELOAD=true` is set on the MCP container, so the tool registers within seconds — no restart needed.

---

## Run tests

```sh
# Unit tests for the assert_dash_write guard (no IBM i required)
python -m unittest discover tests -v
```

---

## Tear down

```sh
docker compose down -v                                              # stop services + drop pgvector volume
docker exec ixora-dash-api python scripts/ibmi_provision.py --teardown   # DLTUSRPRF + DLTLIB on the IBM i
```

---

## Files of interest

| Path | What it does |
|---|---|
| `dash/team.py` | Team composition (Leader + Analyst + Engineer, coordinate mode) |
| `dash/agents/{analyst,engineer}.py` | Agent definitions |
| `dash/ibmi/tools.py` | Per-agent tool builders (MCP for reads, materialize for writes) |
| `dash/ibmi/session.py` | mapepire connection helpers + `assert_dash_write` |
| `dash/ibmi/materialize.py` | The Engineer's only write tool |
| `dash/instructions.py` | Per-role system prompts |
| `dash/settings.py` | `default_model()` factory + Knowledge/Learning wiring |
| `tools/dash.yaml` | 5 curated read tools over DASHDATA |
| `tools/dashwork.yaml` | Discovery tools over DASHWORK |
| `scripts/ibmi_provision.py` | One-time IBM i bootstrap (libs + profiles) |
| `scripts/load_ibmi_data.py` | Seed DASHDATA with synthetic SaaS data |
| `knowledge/` | Curated table metadata, validated queries, business rules |

---

## Deploying

See [RAILWAY.md](RAILWAY.md) for Railway deployment.

---

## See also

- [Original `agno-dev/dash`](https://github.com/agno-agi/dash) — the PostgreSQL source this is ported from.
- [`ixora-template`](../ixora-template) — the reference IBM i agent template this borrows the `default_model()` factory and MCP wiring patterns from.
- [Agno docs](https://docs.agno.com) — framework reference.
- [IBM i MCP server docs](https://ibm-d95bab6e.mintlify.app/) — YAML tool schema, env vars, auth modes.
- [mapepire-python](https://github.com/Mapepire-IBMi/mapepire-python) — the Python client for the IBM i daemon.
