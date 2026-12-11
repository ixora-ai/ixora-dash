#!/usr/bin/env bash
# Set up dash on a running Ixora instance, in order:
#
#   1. start the dash-pg and dash-mongo databases on the instance's network
#   2. load the Acme Analytics tables, then create the dash_ro and dash_eng
#      logins in Postgres
#   3. create the dash_ctx_ro and dash_ctx_rw logins in MongoDB, then load
#      context/ into the database dash
#   4. store the connections dash_ro, dash_eng, dash_ctx_ro and dash_ctx_rw
#      on the instance
#   5. push the dash-workflow skill
#   6. apply the Analyst and the Engineer, then the team
#
# Every step can run again: the data and the context reload, the logins and
# the connections get the passwords from .env again, and an unchanged manifest
# applies as "unchanged". The saved queries and view notes in MongoDB stay.
# Run it from anywhere; it reads .env from the repository root.
#
# Environment (from .env or the shell):
#   DASH_PG_ADMIN_PASSWORD, DASH_RO_PASSWORD, DASH_ENG_PASSWORD,
#   DASH_MONGO_ADMIN_PASSWORD, DASH_CTX_RO_PASSWORD, DASH_CTX_RW_PASSWORD
#                  required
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
for var in DASH_PG_ADMIN_PASSWORD DASH_RO_PASSWORD DASH_ENG_PASSWORD \
  DASH_MONGO_ADMIN_PASSWORD DASH_CTX_RO_PASSWORD DASH_CTX_RW_PASSWORD; do
  if [[ -z "${!var:-}" ]]; then
    echo "Set $var in .env (copy example.env) or in the shell." >&2
    exit 1
  fi
done
# The MongoDB connections carry the password inside their URI, as it is.
for var in DASH_CTX_RO_PASSWORD DASH_CTX_RW_PASSWORD; do
  if [[ ! "${!var}" =~ ^[A-Za-z0-9._~-]+$ ]]; then
    echo "$var may hold only letters, digits and - . _ ~, because it goes into a MongoDB URI." >&2
    exit 1
  fi
done

read -r -a compose <<<"${COMPOSE:-docker compose}"
read -r -a ixora <<<"${IXORA:-ixora}"
export COMPOSE="${compose[*]}"

step() { printf '\n==> %s\n' "$*"; }

# Run a check until it succeeds, for up to two minutes.
wait_for() {
  for _ in $(seq 1 60); do
    if "$@" >/dev/null 2>&1; then
      return 0
    fi
    sleep 2
  done
  "$@" >/dev/null
}

step "Start the databases (network ${IXORA_NETWORK:-ixora_default})"
"${compose[@]}" up -d dash-pg dash-mongo
wait_for "${compose[@]}" exec -T dash-pg pg_isready -h 127.0.0.1 -U postgres -d acme
# The address on the compose network, not 127.0.0.1: the temporary server of
# the first start listens only on 127.0.0.1 and stops after it creates root.
wait_for "${compose[@]}" exec -T dash-mongo \
  mongosh --quiet --norc mongodb://dash-mongo:27017/admin --eval "db.adminCommand('ping')"

psql_in_container() {
  "${compose[@]}" exec -T dash-pg psql -X -q -v ON_ERROR_STOP=1 -U postgres -d acme "$@"
}

step "Load the Acme Analytics data"
python3 scripts/generate_data.py --sql - | psql_in_container -f - >/dev/null

step "Create the Postgres logins dash_ro and dash_eng"
psql_in_container -f - <scripts/roles.sql

step "Create the MongoDB logins dash_ctx_ro and dash_ctx_rw"
scripts/mongo_exec.sh <scripts/mongo_logins.js

step "Load context/ into the MongoDB database dash"
python3 scripts/load_context.py

# Add a connection, or send its password again when it exists.
store_connection() {
  local name="$1" password="$2"
  shift 2
  if "${ixora[@]}" connections get "$name" >/dev/null 2>&1; then
    printf '%s' "$password" | "${ixora[@]}" connections update "$name" --password-stdin
  else
    printf '%s' "$password" | "${ixora[@]}" connections add "$name" "$@" --password-stdin
  fi
}

step "Store the connections dash_ro, dash_eng, dash_ctx_ro and dash_ctx_rw"
store_connection dash_ro "$DASH_RO_PASSWORD" --type postgres \
  --database-url postgres://dash_ro@dash-pg:5432/acme
store_connection dash_eng "$DASH_ENG_PASSWORD" --type postgres \
  --database-url postgres://dash_eng@dash-pg:5432/acme --access read_write
# ${PASSWORD} stays literal: the instance fills it from its vault.
# shellcheck disable=SC2016
store_connection dash_ctx_ro "$DASH_CTX_RO_PASSWORD" --type mongodb \
  --set uri='mongodb://dash_ctx_ro:${PASSWORD}@dash-mongo:27017/dash'
# shellcheck disable=SC2016
store_connection dash_ctx_rw "$DASH_CTX_RW_PASSWORD" --type mongodb \
  --set uri='mongodb://dash_ctx_rw:${PASSWORD}@dash-mongo:27017/dash' --access read_write

step "Push the dash-workflow skill"
"${ixora[@]}" agents skills push skills/dash-workflow

# teardown.sh archives the agents and the team, and an archived id stays
# reserved. Restore each one first, so that apply can write a new version.
# The restore fails harmlessly for an id that is live or was never applied.
for id in dash-analyst dash-engineer dash; do
  "${ixora[@]}" components restore "$id" >/dev/null 2>&1 || true
done

step "Apply the Analyst and the Engineer"
# --yes lends the personal connections to everyone who may run the agents,
# without a prompt.
"${ixora[@]}" agents apply agents/analyst --yes
"${ixora[@]}" agents apply agents/engineer --yes

step "Apply the team"
"${ixora[@]}" teams apply teams/dash

step "Done"
echo "Try: ${ixora[*]} teams run dash 'What is our current MRR?'"
