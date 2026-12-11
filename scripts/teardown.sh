#!/usr/bin/env bash
# Remove dash from the Ixora instance and delete the database, in the reverse
# order of setup.sh: the team, the two agents, the skill, the connections, and
# then the dash-pg container and its volume.
#
# Ixora archives agents and teams rather than erasing them, so their ids stay
# reserved; setup.sh restores them before it applies again. The shared file
# store dash (saved queries and view notes) stays on the instance, because no
# command or agent tool deletes a stored file. The learnings stay as well; an
# admin removes one with `ixora learnings delete <learning_id>`.
#
# A step that fails is reported and the script goes on, so it also cleans up
# after a partial setup. Environment: as for setup.sh (COMPOSE, IXORA).
set -uo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root" || exit 1

if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi
read -r -a compose <<<"${COMPOSE:-docker compose}"
read -r -a ixora <<<"${IXORA:-ixora}"

failed=0
run() {
  echo "+ $*"
  "$@" || { echo "  (failed, continuing)" >&2; failed=1; }
}

run "${ixora[@]}" teams delete dash
run "${ixora[@]}" agents delete dash-analyst
run "${ixora[@]}" agents delete dash-engineer
run "${ixora[@]}" agents skills delete dash-context
run "${ixora[@]}" connections remove dash_ro dash_eng
run "${compose[@]}" down -v

if ((failed)); then
  echo "Some steps failed; see the messages above." >&2
  exit 1
fi
echo "dash removed."
