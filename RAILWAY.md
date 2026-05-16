# Deploying ixora-dash to Railway

Railway hosts `agentos-db` (Postgres + pgvector) and `dash-api`. The IBM i system stays where it is — Railway just needs to reach it.

## Prerequisites

- A provisioned IBM i (run `scripts/ibmi_provision.py` and `scripts/load_ibmi_data.py` against it first — see the main [README](README.md)).
- The IBM i mapepire daemon (port 8076) must be reachable from Railway. That means **either** a public-internet hostname **or** a private network link (Tailscale, WireGuard, IBM Cloud private endpoint, etc.).
- The [Railway CLI](https://docs.railway.com/guides/cli) installed and logged in.
- A `JWT_VERIFICATION_KEY` from [os.agno.com](https://os.agno.com) for production auth.

## What deploys where

| Component | Where it runs | Notes |
|---|---|---|
| `agentos-db` (Postgres) | Railway managed Postgres or the pgvector image | Holds sessions, traces, knowledge embeddings, learning |
| `dash-api` (Agno team) | Railway service | Calls the MCP server over the internal Railway network |
| `ibmi-mcp-server` | **Railway service alongside `dash-api`** | Stateless; same image as local |
| Db2 for i (DASHDATA, DASHWORK) | Your IBM i | Reachable from Railway via `DB2I_HOST` |

Each Railway service runs the same container image as the local `docker compose` stack — no per-environment Dockerfile.

## Step 1 — Production env file

Railway deployment uses `.env.production` so production secrets stay separate from local dev.

```sh
cp example.env .env.production
# Edit .env.production:
#  - DB2I_HOST                  → public/private hostname of your IBM i
#  - DASH_IBMI_ENG_USER/PASS    → DASHENG profile (from scripts/ibmi_provision.py)
#  - DASH_IBMI_MCP_USER/PASS    → DASHMCP profile
#  - ANTHROPIC_API_KEY or OPENAI_API_KEY
```

## Step 2 — Deploy infrastructure

```sh
railway login
./scripts/railway_up.sh
```

`railway_up.sh` creates the Railway project, a Postgres service, and the application service. The app service will crash-loop until the JWT key is added in step 4 — expected.

## Step 3 — Deploy the IBM i MCP server alongside `dash-api`

`ibmi-mcp-server` is published to GHCR; Railway can pull it directly. Add a service from the image `ghcr.io/ibm/ibmi-mcp-server:v0.5.1` and set env vars from `.env.production`:

```
DB2i_HOST       (lowercase i — required by the IBMiConnectionPool)
DB2i_USER       = ${DASH_IBMI_MCP_USER}
DB2i_PASS       = ${DASH_IBMI_MCP_PASS}
DB2i_PORT       = 8076
DB2i_JDBC_OPTIONS = naming=system;libraries=DASHDATA,DASHWORK;access=read only
DB2I_HOST/_USER/_PASS/_PORT   (also set in uppercase — needed by tools/*.yaml ${VAR} substitution)
MCP_TRANSPORT_TYPE = http
MCP_HTTP_PORT      = 3010
MCP_HTTP_HOST      = 0.0.0.0
TOOLS_YAML_PATH    = /usr/src/app/tools
IBMI_ENABLE_DEFAULT_TOOLS = true
YAML_AUTO_RELOAD          = true
```

Mount the `tools/` directory into the container at `/usr/src/app/tools` if you want curated tools — Railway volumes or a small init container that pulls them from the repo both work.

Once deployed, give the service an internal name (e.g. `ibmi-mcp-server`) so `dash-api` can reach it at `http://ibmi-mcp-server.railway.internal:3010/mcp`.

## Step 4 — Generate and add the JWT key

Production requires a `JWT_VERIFICATION_KEY` from [AgentOS](https://os.agno.com). You need the Railway public domain from step 2 to set this up.

1. Copy your Railway domain from the output of step 2 (e.g. `dash-production-xxxx.up.railway.app`).
2. Open [os.agno.com](https://os.agno.com) and log in.
3. **OS → Live → Paste your Railway URL.**
4. **Settings → generate a key pair.**
5. Add the public key to `.env.production` (wrap in single quotes — preserves line breaks):

```sh
JWT_VERIFICATION_KEY='-----BEGIN PUBLIC KEY-----
MIIBIjANBgkq...
-----END PUBLIC KEY-----'
```

## Step 5 — Push environment and redeploy

```sh
./scripts/railway_env.sh
./scripts/railway_redeploy.sh
```

`railway_env.sh` reads `.env.production` and sets each variable on every service — safe to re-run, handles multi-line values (PEM keys) correctly.

`railway_redeploy.sh` triggers a new deployment of the updated containers.

## Production operations

Database/knowledge scripts must run inside Railway's network — the internal Postgres hostname isn't reachable from your laptop:

```sh
railway ssh --service dash-api
# Inside the container:
python scripts/load_knowledge.py
```

(`scripts/load_ibmi_data.py` and `scripts/ibmi_provision.py` run from **your laptop**, not Railway — they talk to the IBM i directly, so Railway has nothing to do with them.)

Operations that work from your laptop:

```sh
railway logs --service dash-api
railway logs --service ibmi-mcp-server
railway open
```

## Security model in production

`RUNTIME_ENV=prd` (the default in production) flips Agno's [RBAC](https://docs.agno.com/agent-os/security/rbac) on. Without a valid `JWT_VERIFICATION_KEY`, every endpoint returns 401.

Local development sets `RUNTIME_ENV=dev` (via `docker compose`) — no JWT needed.

This is the API-level layer. The IBM i layer (DASHENG vs DASHMCP authorities, JDBC `access=read only`, `assert_dash_write`) is unchanged in production — it's enforced inside the agent runtime, not in Railway config.

## Bumping the MCP server version in production

```sh
# In .env.production:
MCP_SERVER_VERSION=v0.5.2

./scripts/railway_env.sh
railway redeploy --service ibmi-mcp-server
```

## Troubleshooting

- **`Db2i configuration not found` on default tools** — `DB2i_*` env vars (lowercase i) weren't set on the MCP service. Set them in both casings as shown in step 3.
- **Agent gets "Session terminated" repeatedly** — `dash-api` started before `ibmi-mcp-server` was healthy. Restart `dash-api`: `railway redeploy --service dash-api`.
- **MCP server can't reach IBM i** — the IBM i must be network-reachable from the Railway egress. Most IBM i shops put the daemon behind a private link; configure that link first, then point `DB2I_HOST` at the private hostname Railway sees.
