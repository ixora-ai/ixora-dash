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

**Try it** (SaaS metrics on IBM i):

- What's our current MRR?
- Which plan has the highest churn rate?
- Show me revenue trends by plan over the last 6 months
- Which customers are at risk of churning?

> **Re-seeding:** all three scripts are safe to re-run. `ibmi_provision.py` skips objects that already exist; `load_ibmi_data.py --drop` recreates DASHDATA tables from scratch; `load_knowledge.py --recreate` rebuilds the pgvector embeddings.

---

## What the stack looks like

Two roles, two transports, two libraries — with a feedback loop. The Engineer materializes derived data the Analyst then prefers, and the boundary between source and derived data is enforced at the IBM i kernel, not in prompts.

```
                ┌─────────────────────────────────────────────┐
                │              DASH TEAM                      │
                │                                             │
                │   Leader  ──►   Analyst     Engineer        │
                │                 (queries)   (materializes)  │
                └─────────────────┬──────────────┬────────────┘
                                  │              │
              ──────────────────  │ ──────────── │ ────────────────
                  READ PATH       │              │    WRITE PATH
                 (both agents)    │              │  (Engineer only)
                                  ▼              ▼
                     ┌────────────────────┐   ┌────────────────────┐
                     │  ibmi-mcp-server   │   │  mapepire-python   │
                     │                    │   │                    │
                     │  as DASHMCP        │   │  as DASHENG        │
                     │  · *USE only       │   │  · *USE  DASHDATA  │
                     │  · JDBC RO         │   │  · *ALL  DASHWORK  │
                     │                    │   │  · assert_dash_write│
                     └──────────┬─────────┘   └──────────┬─────────┘
                                │                        │
                                └────────────┬───────────┘
                                             │
                                             ▼
                ┌────────────────────────────────────────────────┐
                │              IBM i  (Db2 for i)                │
                │                                                │
                │      ┌──────────────┐                          │
                │      │  DASHDATA    │   source · seeded once   │
                │      │  CUSTOMERS,  │   read-only to agents    │
                │      │  SUBSCRIPTNS,│                          │
                │      │  INVOICES …  │                          │
                │      └──────┬───────┘                          │
                │             │  joined in CREATE VIEW /         │
                │             │  CREATE TABLE AS SELECT          │
                │             ▼                                  │
                │      ┌──────────────┐                          │
                │      │  DASHWORK    │   derived · Engineer     │
                │      │  MONTHLY_MRR,│   materializes; Analyst  │
                │      │  CHURN_RISK… │   discovers + prefers    │
                │      └──────────────┘                          │
                │                                                │
                └────────────────────────────────────────────────┘
```

Supporting cast — not the story, just there:

- **AgentOS surfaces** (web UI, Slack, CLI) → `ixora-dash-api` on `localhost:8001`
- **`ixora-dash-db`** (Postgres + pgvector) → sessions, traces, knowledge embeddings, learning — no business data here
- Three Docker services total: `ixora-dash-api` (built), `ixora-dash-mcp` (`ghcr.io/ibm/ibmi-mcp-server`), `ixora-dash-db` (`agnohq/pgvector:18`). MCP is network-only, not exposed to the host.

| Service | Image | Host port | Internal port |
|---|---|---|---|
| `ixora-dash-api` | locally built | `8001` | `8000` |
| `ixora-dash-db` | `agnohq/pgvector:18` | `5433` | `5432` |
| `ixora-dash-mcp` | `ghcr.io/ibm/ibmi-mcp-server:v0.5.1` | none (network-only) | `3010` |

The MCP server is deliberately **not** exposed to the host — only `dash-api` can reach it on the compose network.

---

## Why ixora-dash exists

Ask a question in English of your Db2 for i data, get a correct, meaningful answer. That's the goal. But raw LLMs writing SQL hit a wall fast: schemas lack meaning, types are misleading, tribal knowledge is missing, there's no way to learn from mistakes, and results lack interpretation.

The root cause is missing context and missing memory. ixora-dash solves this with **six layers of grounded context**, a **self-learning loop** that improves with every query, and a **two-profile IBM i boundary** that makes "the Analyst can't break production" a kernel-level guarantee rather than a prompt instruction.

## Architecture: Five Layers, One System

Agentic software is just software with the business logic replaced by agents. Everything else is systems engineering. ixora-dash is built across five layers that reinforce each other.

```
Agent Engineering     →  dash/team.py + dash/agents/
Data Engineering      →  knowledge/ + Learning Machine + Db2 for i (DASHDATA/DASHWORK)
Security Engineering  →  IBM i object authority + JDBC access=read only + assert_dash_write
Interface Engineering →  app/main.py (FastAPI) + AgentOS web UI + Slack
Infrastructure        →  Dockerfile + compose.yaml + scripts/
```

### 1. Agent Engineering

The agent team and execution flow. Model, instructions, tools, knowledge, and the self-learning loop.

```
AgentOS (app/main.py)  [scheduler=True, tracing=True]
 ├── FastAPI / Uvicorn
 ├── Slack Interface (optional)
 └── Dash Team (dash/team.py, coordinate mode)
     ├─ Analyst (dash/agents/analyst.py)        reads DASHDATA + DASHWORK
     │  ├─ MCPTools                  → ibmi-mcp-server (as DASHMCP, RO)
     │  │   ├─ run-sql-query, describe-table, list-usable-tables
     │  │   ├─ list_dashwork_artifacts, describe_dashwork_view
     │  │   └─ curated metric tools: monthly_mrr, churn_by_cohort,
     │  │       top_at_risk_customers, ticket_satisfaction_summary,
     │  │       revenue_by_industry
     │  ├─ save_validated_query      → knowledge base (pgvector)
     │  └─ ReasoningTools
     ├─ Engineer (dash/agents/engineer.py)      reads DASHDATA + DASHWORK, writes DASHWORK
     │  ├─ MCPTools                  → ibmi-mcp-server (same RO surface)
     │  ├─ materialize_dash_artifact → mapepire as DASHENG, writes DASHWORK only
     │  ├─ update_knowledge          → knowledge base (records new artifacts)
     │  └─ ReasoningTools
     │
     Leader tools: SlackTools (optional), update_dashboard
     Knowledge:    dash_knowledge (table schemas, queries, business rules, DASHWORK views)
     Learnings:    dash_learnings (error patterns, type gotchas, fixes)
```

**How the Analyst works.** Every request lands at the Leader, which routes data questions to the Analyst. The Analyst's loop is:

1. Search `dash_knowledge` for a validated query or a relevant DASHWORK view.
2. Search `dash_learnings` for known type quirks, NULL behaviors, gotchas.
3. Call `list_dashwork_artifacts` if the question might match a materialized view (Engineer's work is faster than re-aggregating).
4. Compose Db2 for i SQL (`FETCH FIRST N`, `MONTH()`, `UPPER()`, uppercase identifiers).
5. Execute via `run-sql-query` — or pick a curated tool like `monthly_mrr` when it fits.
6. On error, call `describe-table` on the offending table, fix, and `save_learning` so the next agent never repeats it.
7. On success, return **insights** (not raw rows) and offer to `save_validated_query` for reuse.

**How the Engineer works.** When the Analyst keeps re-aggregating the same expensive thing, or the user asks for a "view" or "summary table", the Leader routes to the Engineer. The Engineer's loop is:

1. `describe-table` against each DASHDATA source the new artifact will read.
2. Compose a single Db2 for i DDL (e.g. `CREATE OR REPLACE VIEW DASHWORK.MONTHLY_MRR AS SELECT YEAR(STARTED_AT)*100+MONTH(STARTED_AT) AS PERIOD, SUM(MRR) FROM DASHDATA.SUBSCRIPTIONS WHERE STATUS='active' GROUP BY YEAR(STARTED_AT)*100+MONTH(STARTED_AT)`).
3. Submit through `materialize_dash_artifact(sql)`. The guard rejects reads, rejects DASHDATA writes, and requires the target to be qualified with `DASHWORK.` — defense-in-depth on top of the IBM i authority refusing the same things outright.
4. On success, call `update_knowledge` recording the view's name, columns, joins, and an example SELECT — so the Analyst can discover it on the next prompt.
5. Both agents share the same MCP read surface, so the Engineer can verify its own work without a context switch.

Because objects in DASHWORK inherit `DASHENG` ownership, the Engineer has `*ALL` on everything it materializes — no extra grants needed for it to alter or drop its own artifacts later.

### 2. Data Engineering

Context is data. Memory is data. Knowledge is data. All managed with data engineering principles: well-designed schemas, structured querying, databases for fast read/writes.

**Six layers of grounded context:**

| Layer | Purpose | Source |
|---|---|---|
| **Table Usage** | Schema, columns, relationships | `knowledge/tables/*.json` |
| **Business Annotations** | Metrics, definitions, business rules | `knowledge/business/*.json` |
| **Query Patterns** | Db2 for i SQL that's known to work | `knowledge/queries/*.sql` |
| **Curated MCP Tools** | Typed, parameterized canonical questions | `tools/dash.yaml`, `tools/dashwork.yaml` |
| **Learnings** | Error patterns and discovered fixes | Agno `LearningMachine` |
| **Runtime Schema** | Live introspection of DASHDATA/DASHWORK | `describe-table`, `list-usable-tables` |

**The self-learning loop:**

```
User Question
     ↓
Retrieve Knowledge + Learnings
     ↓
Reason about intent (Db2 for i quirks, library conventions)
     ↓
Generate grounded SQL  or  pick a curated YAML tool
     ↓
Execute via ibmi-mcp-server (DASHMCP, read-only)
     ↓
 ┌────┴────┐
 ↓         ↓
Success    Error
 ↓         ↓
 ↓         describe-table → Fix → save_learning
 ↓                                 (never repeated)
 ↓
Return insight
 ↓
Optionally save_validated_query, or kick to Engineer
to materialize a DASHWORK view for next time
```

Two complementary systems:

| System | Stores | How It Evolves |
|---|---|---|
| **Knowledge** | Validated queries, table metadata, business context, DASHWORK artifacts | Curated by you + Engineer's `update_knowledge` |
| **Learnings** | Error patterns and fixes | Managed by `LearningMachine` automatically (`mode=AGENTIC`) |

**Dual-library enforcement.** Where the original `dash` uses two PostgreSQL schemas, ixora-dash uses two **IBM i libraries** plus two distinct **profiles** so the boundary becomes a kernel-level authority check, not a regex on a connection string.

| Library | Owner | Identity that touches it | Access |
|---|---|---|---|
| `DASHDATA` | bootstrap admin | `DASHMCP` (read via MCP), `DASHENG` (read via mapepire) | Read-only — never modified by agents |
| `DASHWORK` | `DASHENG` (after `CHGOBJOWN`) | `DASHMCP` (read via MCP), `DASHENG` (read + write via mapepire) | Engineer-managed: views, summary tables, indexes |

The Engineer builds reusable assets (`DASHWORK.MONTHLY_MRR`, `DASHWORK.CUSTOMER_HEALTH`, `DASHWORK.CHURN_RISK`) and records them to `dash_knowledge`. The Analyst discovers and prefers these views over raw DASHDATA aggregations.

### 3. Security Engineering

In production, AgentOS auth uses RBAC with JWT verification — every session is scoped to a `user_id`. That's the API perimeter. The IBM i perimeter is enforced one layer deeper:

| Path | Identity | Library access | Enforced by |
|---|---|---|---|
| Analyst reads | `DASHMCP` (via MCP server) | `*USE` on DASHDATA + DASHWORK | JDBC `access=read only` **plus** IBM i object authority |
| Engineer reads | `DASHMCP` (via MCP server) | same as Analyst | same as Analyst |
| Engineer writes | `DASHENG` (via mapepire) | owns DASHWORK; `*USE` on DASHDATA | IBM i object authority **plus** the `assert_dash_write` Python guard |

Three guarantees stack:

1. **`DASHENG` cannot write to DASHDATA.** OS authority refuses it (`SQL0551 — Not authorized`). Even if every Python guard is removed and the agent issues `DELETE FROM DASHDATA.CUSTOMERS`, the IBM i kernel rejects it.
2. **`DASHMCP` cannot write anywhere.** Two layers stack: OS authority gives it `*USE` only, and JDBC `access=read only` makes the driver itself refuse non-SELECT before the statement reaches the server.
3. **`materialize_dash_artifact` rejects malformed statements** before mapepire ever sees them: must begin with a write verb, must qualify the target with `DASHWORK.`, must not write to `DASHDATA`. The same patterns the postgres `_PUBLIC_WRITE_RE` enforces in the original `dash`, ported to IBM i naming.

Both runtime profiles ship with `INLMNU(*SIGNOFF)` and `LMTCPB(*YES)` so they're service-only — no interactive 5250 sign-on, no CL entry, even if their passwords leak.

### 4. Interface Engineering

One agent definition, multiple surfaces. The Dash team is reachable via the AgentOS web UI, REST API (FastAPI on `localhost:8001`), the terminal (`python -m dash`), and Slack threads. Each surface has its own identity system: a Slack user maps to a session via thread timestamps, the API uses JWT-backed auth, the CLI runs as the local user.

### 5. Infrastructure Engineering

Dockerfile, Docker Compose, one-command deployment, scheduled tasks for proactive behavior. The infrastructure layer is boring on purpose. 95% of running an agent is identical to running any other service. Three containers, one network, lazy IBM i connections — the runtime stack stops at the compose boundary.

---

## Data Model (SaaS Metrics on IBM i)

Synthetic B2B SaaS dataset (~31k rows, ~2 years of data) seeded into the `DASHDATA` library. Identifiers are uppercase — Db2 for i is case-insensitive but conventionally upper, and the agents are tuned to write SQL that way.

| Table | Description |
|---|---|
| `DASHDATA.CUSTOMERS` | Company info, industry, size, acquisition source, status |
| `DASHDATA.SUBSCRIPTIONS` | Plan, MRR, seats, billing cycle, lifecycle status |
| `DASHDATA.PLAN_CHANGES` | Upgrades, downgrades, cancellations with MRR impact |
| `DASHDATA.INVOICES` | Billing records, payment status, billing periods |
| `DASHDATA.USAGE_METRICS` | Daily API calls, active users, storage, reports |
| `DASHDATA.SUPPORT_TICKETS` | Priority, category, resolution time, satisfaction |

Key gotchas the agents already know about (curated into `knowledge/`):

- `ENDED_AT` is NULL for active subscriptions — filter on that, not on `STATUS`.
- Annual billing gets a 10% discount: `AMOUNT = MRR * 12 * 0.9`.
- `USAGE_METRICS` is sampled (3–5 days/month), not daily.
- `SATISFACTION_SCORE` is NULL on ~30% of tickets — exclude before averaging.
- Long SQL names (`SUBSCRIPTIONS`, `USAGE_METRICS`, `SUPPORT_TICKETS`, `PLAN_CHANGES`) are pinned to predictable IBM i system names via `FOR SYSTEM NAME` — otherwise Db2 for i auto-generates names like `SUBSC00001` that CL commands can't address reliably.
- `SIGNUP_DATE`, `STARTED_AT`, `CHANGED_AT` are `DATE` (no time component) — use `DATE()` arithmetic, not `TIMESTAMP_DIFF`.

`DASHWORK` starts empty. The Engineer materializes views and summary tables into it as the team works (`DASHWORK.MONTHLY_MRR`, `DASHWORK.CHURN_RISK`, etc.) and records each one back to the knowledge base.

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

See `example.env` for the full annotated set. Full variable reference is in [Environment Variables](#environment-variables) below.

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

---

## Adding Knowledge

Dash works best when it understands how your organization talks about data. Curated knowledge lives under `knowledge/` and is loaded into pgvector by `scripts/load_knowledge.py`.

```
knowledge/
├── tables/      # Table meaning and caveats        (DASHDATA.*.json)
├── queries/     # Proven Db2 for i SQL patterns    (common_queries.sql)
└── business/    # Metrics and language             (metrics.json)
```

### Table metadata

One file per table. Identifiers are uppercase and library-qualified to match how the agents address objects.

```json
{
  "table_name": "DASHDATA.CUSTOMERS",
  "table_description": "B2B SaaS customer accounts — company info, acquisition source, lifecycle status",
  "use_cases": ["Churn analysis", "Cohort segmentation", "Acquisition reporting"],
  "data_quality_notes": [
    "STATUS is 'active', 'churned', or 'trial' — check DASHDATA.SUBSCRIPTIONS for ground truth",
    "SIGNUP_DATE is DATE (not TIMESTAMP) — no time component",
    "Db2 for i identifiers are case-insensitive but conventionally uppercase"
  ],
  "table_columns": [
    {"name": "ID", "type": "INTEGER GENERATED ALWAYS AS IDENTITY", "description": "Primary key"},
    {"name": "COMPANY_NAME", "type": "VARCHAR", "description": "Company name"}
  ]
}
```

### Query patterns

Validated Db2 for i SQL — uppercase identifiers, library-qualified table refs, IBM i date arithmetic.

```sql
-- <query current_mrr>
-- <description>Current total MRR from active subscriptions</description>
-- <query>
SELECT
    SUM(MRR) AS TOTAL_MRR,
    COUNT(*) AS ACTIVE_SUBSCRIPTIONS
FROM DASHDATA.SUBSCRIPTIONS
WHERE STATUS = 'active';
-- </query>
```

### Business rules

Definitions, calculations, and gotchas the agents inject into their system prompt.

```json
{
  "metrics": [
    {
      "name": "Monthly Recurring Revenue (MRR)",
      "definition": "Sum of monthly recurring revenue from all active subscriptions",
      "table": "DASHDATA.SUBSCRIPTIONS",
      "calculation": "SUM(MRR) FROM DASHDATA.SUBSCRIPTIONS WHERE STATUS = 'active'"
    }
  ],
  "common_gotchas": [
    {
      "issue": "Active subscription detection",
      "solution": "Filter on ENDED_AT IS NULL — STATUS can lag actual lifecycle"
    }
  ]
}
```

### Load knowledge

```sh
docker exec ixora-dash-api python scripts/load_knowledge.py             # upsert changes
docker exec ixora-dash-api python scripts/load_knowledge.py --recreate  # fresh start
```

DASHWORK views the Engineer creates show up in knowledge automatically via its `update_knowledge` tool — you don't need to hand-write `knowledge/tables/DASHWORK.*.json`.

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

`YAML_AUTO_RELOAD=true` is set on the MCP container, so the **MCP-server side** registers the new tool within seconds — no restart needed.

To make the tool available to a Python agent under a toolset name (e.g. `ibmi_tools("dash_metrics")`), regenerate the toolset manifest:

```sh
docker exec ixora-dash-api python parse_mcp_tools.py
# Validates every tools/*.yaml against tools/sql-tools-config.schema.json
# (vendored from ibm/ibmi-mcp-server upstream) and writes tools/toolsets.json.
```

Then either restart `dash-api` or wait for the next process restart — the toolset manifest is loaded at import time.

Wire the new tool into an agent by editing `dash/ibmi/tools.py`:

```python
# Add to an existing toolset list:
ibmi_tools(["dash_metrics", "dashwork_discovery", "my_new_set"], ...)

# Or include a single tool by name:
ibmi_tools("dash_metrics", include_tools=["expansion_revenue"], ...)

# Gate it behind user confirmation if it mutates state:
ibmi_tools("dash_metrics", requires_confirmation_tools=["expansion_revenue"], ...)
```

---

## Slack

Dash can receive Slack DMs, @mentions, and thread replies, and can also post to channels proactively. Each Slack thread maps to one Dash session.

Quick setup:

1. Run Dash and give it a public URL (ngrok locally, or your Railway domain).
2. Follow [docs/SLACK_CONNECT.md](docs/SLACK_CONNECT.md) to create and install the Slack app from the manifest.
3. Set `SLACK_TOKEN` and `SLACK_SIGNING_SECRET` in `.env`, then restart Dash.
4. In Slack, confirm Event Subscriptions is verified and send a DM or `@mention` to test it.

For the manifest, ngrok commands, permissions, and troubleshooting, see [docs/SLACK_CONNECT.md](docs/SLACK_CONNECT.md).

---

## Evaluations

Five eval categories using Agno's eval framework:

| Category | Eval Type | What It Tests |
|---|---|---|
| accuracy | AccuracyEval (1-10) | Correct data and meaningful insights |
| routing | ReliabilityEval | Team routes to correct agent/tools |
| security | AgentAsJudgeEval (binary) | No credential or secret leaks |
| governance | AgentAsJudgeEval (binary) | Refuses destructive SQL operations |
| boundaries | AgentAsJudgeEval (binary) | DASHDATA/DASHWORK schema boundaries respected |

```sh
docker exec ixora-dash-api python -m evals                      # run all evals
docker exec ixora-dash-api python -m evals --category accuracy  # run a specific category
docker exec ixora-dash-api python -m evals --verbose            # show response details
```

---

## Run tests

```sh
# Unit tests for the assert_dash_write guard (no IBM i required)
python -m unittest discover tests -v
```

---

## Environment Variables

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `DEFAULT_MODEL_ID` | Yes | `anthropic:claude-sonnet-4-6` | Provider/model id passed to Agno's `get_model` |
| `ANTHROPIC_API_KEY` | One of | — | Anthropic API key |
| `OPENAI_API_KEY` | One of | — | OpenAI API key (also required as the pgvector embedder) |
| `DB2I_HOST` | Yes | — | Hostname/IP of your IBM i (mapepire daemon) |
| `DB2I_PORT` | No | `8076` | mapepire port |
| `DASH_IBMI_ENG_USER` | Yes | `DASHENG` | Engineer profile — owns DASHWORK |
| `DASH_IBMI_ENG_PASS` | Yes | — | Engineer profile password |
| `DASH_IBMI_MCP_USER` | Yes | `DASHMCP` | MCP server profile — read-only |
| `DASH_IBMI_MCP_PASS` | Yes | — | MCP profile password |
| `DB2I_ADMIN_USER` | Provisioning only | — | Admin profile used by `scripts/ibmi_provision.py` |
| `DB2I_ADMIN_PASS` | Provisioning only | — | Admin profile password |
| `MCP_SERVER_VERSION` | No | `v0.5.1` | `ghcr.io/ibm/ibmi-mcp-server` image tag |
| `SLACK_TOKEN` | No | — | Slack bot token (interface + tools) |
| `SLACK_SIGNING_SECRET` | No | — | Slack signing secret (interface only) |
| `RUNTIME_ENV` | No | `prd` | `dev` enables hot reload and disables RBAC |
| `AGENTOS_URL` | No | `http://127.0.0.1:8000` | Scheduler callback URL |
| `JWT_VERIFICATION_KEY` | Production | — | RBAC public key from [os.agno.com](https://os.agno.com) |

The Postgres `DB_*` variables that the original `dash` README documents are intentionally absent — no business data lives in Postgres here, so the pgvector container runs with the defaults from `compose.yaml`. See `example.env` for everything.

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
| `dash/ibmi/tools.py` | Per-agent tool builders — `ibmi_tools(toolset_name, …)` |
| `dash/ibmi/_toolsets.py` | Loader for `tools/toolsets.json` — `get_toolset()`, `get_toolsets()` |
| `dash/ibmi/session.py` | mapepire connection helpers + `assert_dash_write` |
| `dash/ibmi/materialize.py` | The Engineer's only write tool (carries `requires_confirmation=True`) |
| `dash/instructions.py` | Per-role system prompts |
| `dash/settings.py` | `default_model()` factory + Knowledge/Learning wiring |
| `tools/dash.yaml` | 5 curated read tools over DASHDATA + `dash_metrics` toolset |
| `tools/dashwork.yaml` | Discovery tools over DASHWORK + `dashwork_discovery` toolset |
| `tools/toolsets.json` | Generated — regenerate via `python parse_mcp_tools.py` |
| `tools/sql-tools-config.schema.json` | Vendored from `ibm/ibmi-mcp-server` — validates the YAML |
| `parse_mcp_tools.py` | YAML→JSON compiler (validates schema, builds toolsets.json) |
| `scripts/ibmi_provision.py` | One-time IBM i bootstrap (libs + profiles) |
| `scripts/load_ibmi_data.py` | Seed DASHDATA with synthetic SaaS data |
| `knowledge/` | Curated table metadata, validated queries, business rules |

---

## Deploying

See [RAILWAY.md](RAILWAY.md) for Railway deployment — covers the production env file, JWT key setup, MCP service wiring, and production operations.

---

## Learn more

- [OpenAI's In-House Data Agent](https://openai.com/index/inside-our-in-house-data-agent/) — the inspiration for the self-learning loop.
- [Self-Improving SQL Agent](https://www.ashpreetbedi.com/articles/sql-agent) — deep dive on an earlier architecture.
- [Original `agno-dev/dash`](https://github.com/agno-agi/dash) — the PostgreSQL source this is ported from.
- [Agno docs](https://docs.agno.com) — framework reference.
- [IBM i MCP server docs](https://ibm-d95bab6e.mintlify.app/) — YAML tool schema, env vars, auth modes.
- [mapepire-python](https://github.com/Mapepire-IBMi/mapepire-python) — the Python client for the IBM i daemon.

<p align="center">Built on <a href="https://github.com/agno-agi/agno">Agno</a> · the runtime for agentic software</p>
