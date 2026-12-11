#!/usr/bin/env bash
# Copy context/*.md into skills/dash-context/references/, the folder the
# dash-context skill ships to the instance. context/ is the only place to edit;
# the references folder is generated and ignored by git.
#
# The script fails when SKILL.md and context/ disagree (a context file that
# SKILL.md does not name, or a name in SKILL.md with no file), and when the
# skill would break the instance's limits of 64 files and 1 MiB.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
src="$root/context"
skill="$root/skills/dash-context"
dest="$skill/references"

shopt -s nullglob
files=("$src"/*.md)
if ((${#files[@]} == 0)); then
  echo "No Markdown files in $src" >&2
  exit 1
fi

status=0
for f in "${files[@]}"; do
  name="$(basename "$f")"
  if ! grep -q "\`$name\`" "$skill/SKILL.md"; then
    echo "SKILL.md does not name context/$name; add it to the table of references." >&2
    status=1
  fi
done
# Every reference SKILL.md names in its table must exist in context/.
# shellcheck disable=SC2016  # the backticks are literal Markdown
while read -r name; do
  if [[ ! -f "$src/$name" ]]; then
    echo "SKILL.md names $name, which is not in context/." >&2
    status=1
  fi
done < <(sed -n 's/^| `\([^`]*\.md\)` |.*/\1/p' "$skill/SKILL.md")
((status == 0)) || exit "$status"

rm -rf "$dest"
mkdir -p "$dest"
cp "${files[@]}" "$dest/"

count=$(( ${#files[@]} + 1 ))
bytes=$(cat "$skill/SKILL.md" "$dest"/*.md | wc -c | tr -d ' ')
if ((count > 64 || bytes > 1048576)); then
  echo "The skill has $count files and $bytes bytes; the instance takes at most 64 files and 1 MiB." >&2
  exit 1
fi
echo "Synced ${#files[@]} context files into skills/dash-context/references/ ($count files, $bytes bytes)."
