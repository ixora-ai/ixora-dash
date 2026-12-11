#!/usr/bin/env bash
# Run the JavaScript read from stdin with mongosh inside the dash-mongo
# container, as its root user, on the database dash. The script fails when the
# JavaScript throws.
#
#   scripts/mongo_exec.sh <scripts/mongo_logins.js
#
# mongosh connects to dash-mongo:27017, the server's address on the compose
# network, so it reaches only the server that the container runs after its
# first start; the temporary server of that first start listens on 127.0.0.1.
# The root password stays in the container: mongosh reads it from the
# container's own environment. Environment (from .env or the shell): COMPOSE
# (default "docker compose"), and the passwords compose.yaml requires.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi
read -r -a compose <<<"${COMPOSE:-docker compose}"

# shellcheck disable=SC2016  # expanded by the shell in the container
"${compose[@]}" exec -T dash-mongo sh -c '
  f=$(mktemp --suffix=.js) || exit 1
  cat >"$f" &&
    mongosh --quiet --norc \
      --username="$MONGO_INITDB_ROOT_USERNAME" \
      --password="$MONGO_INITDB_ROOT_PASSWORD" \
      --authenticationDatabase admin \
      mongodb://dash-mongo:27017/dash "$f"
  status=$?
  rm -f "$f"
  exit "$status"
'
