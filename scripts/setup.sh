#!/usr/bin/env bash
# Set up dash on a running Ixora instance, in order:
#
#   1. start the dash-pg database on the instance's network
#   2. load the Acme Analytics tables, then create the dash_ro and dash_eng logins
#   3. store the connections dash_ro and dash_eng on the instance
#   4. copy context/ into the dash-context skill and push the skill
#   5. apply the Analyst and the Engineer, then the team
#
# Every step can run again: the data reloads, the logins and the connections
# get the passwords from .env again, and an unchanged manifest applies as
# "unchanged". Run it from anywhere; it reads .env from the repository root.
#
# Environment (from .env or the shell):
#   DASH_PG_ADMIN_PASSWORD, DASH_RO_PASSWORD, DASH_ENG_PASSWORD  required
#   IXORA_NETWORK  the instance's network (default ixora_default)
#   COMPOSE        the compose command (default "docker compose")
#   IXORA          the CLI command and its global flags (default "ixora"),
#                  for example IXORA="ixora -i local"
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi
for var in DASH_PG_ADMIN_PASSWORD DASH_RO_PASSWORD DASH_ENG_PASSWORD; do
  if [[ -z "${!var:-}" ]]; then
    echo "Set $var in .env (copy example.env) or in the shell." >&2
    exit 1
  fi
done

read -r -a compose <<<"${COMPOSE:-docker compose}"
read -r -a ixora <<<"${IXORA:-ixora}"

step() { printf '\n==> %s\n' "$*"; }

step "Start the database (network ${IXORA_NETWORK:-ixora_default})"
"${compose[@]}" up -d dash-pg
for _ in $(seq 1 60); do
  if "${compose[@]}" exec -T dash-pg pg_isready -h 127.0.0.1 -U postgres -d acme >/dev/null 2>&1; then
    break
  fi
  sleep 2
done
"${compose[@]}" exec -T dash-pg pg_isready -h 127.0.0.1 -U postgres -d acme >/dev/null

psql_in_container() {
  "${compose[@]}" exec -T dash-pg psql -X -q -v ON_ERROR_STOP=1 -U postgres -d acme "$@"
}

step "Load the Acme Analytics data"
python3 scripts/generate_data.py --sql - | psql_in_container -f - >/dev/null

step "Create the logins dash_ro and dash_eng"
psql_in_container -f - <scripts/roles.sql

# Add a connection, or send its password again when it exists.
store_connection() {
  local name="$1" password="$2"
  shift 2
  if "${ixora[@]}" connections get "$name" >/dev/null 2>&1; then
    printf '%s' "$password" | "${ixora[@]}" connections update "$name" --password-stdin
  else
    printf '%s' "$password" | "${ixora[@]}" connections add "$name" --type postgres "$@" --password-stdin
  fi
}

step "Store the connections dash_ro and dash_eng"
store_connection dash_ro "$DASH_RO_PASSWORD" \
  --database-url postgres://dash_ro@dash-pg:5432/acme
store_connection dash_eng "$DASH_ENG_PASSWORD" \
  --database-url postgres://dash_eng@dash-pg:5432/acme --access read_write

step "Sync the context and push the dash-context skill"
scripts/sync_context.sh
"${ixora[@]}" agents skills push skills/dash-context

# teardown.sh archives the agents and the team, and an archived id stays
# reserved. Restore each one first, so that apply can write a new version.
# The restore fails harmlessly for an id that is live or was never applied.
for id in dash-analyst dash-engineer dash; do
  "${ixora[@]}" components restore "$id" >/dev/null 2>&1 || true
done

step "Apply the Analyst and the Engineer"
# --yes lends the personal connections dash_ro and dash_eng to everyone who
# may run the agents, without a prompt.
"${ixora[@]}" agents apply agents/analyst --yes
"${ixora[@]}" agents apply agents/engineer --yes

step "Apply the team"
"${ixora[@]}" teams apply teams/dash

step "Done"
echo "Try: ${ixora[*]} teams run dash 'What is our current MRR?'"
