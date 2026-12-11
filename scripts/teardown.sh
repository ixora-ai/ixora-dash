#!/usr/bin/env bash
# Remove dash from the Ixora instance and delete both databases, in the
# reverse order of setup.sh: the team, the two agents, the skill, the four
# connections, and then the dash-pg and dash-mongo containers and their
# volumes. Deleting the dash-mongo volume deletes the saved queries and the
# view notes with the context.
#
# Ixora archives agents and teams rather than erasing them, so their ids stay
# reserved; setup.sh restores them before it applies again. The learnings stay
# on the instance: `ixora learnings knowledge` lists what the agents saved.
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
run "${ixora[@]}" agents skills delete dash-workflow
run "${ixora[@]}" connections remove dash_ro dash_eng dash_ctx_ro dash_ctx_rw
run "${compose[@]}" down -v

if ((failed)); then
  echo "Some steps failed; see the messages above." >&2
  exit 1
fi
echo "dash removed."
