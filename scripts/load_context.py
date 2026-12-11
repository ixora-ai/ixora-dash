#!/usr/bin/env python3
"""Load context/*.md into the MongoDB database dash, collection context.

Each file becomes one document, upserted by its name, and the documents of
files that are gone are deleted, so context/ stays the source of truth: edit a
file and run this script again. The script also creates the indexes of the
three collections (context, queries, views): a unique index on each one's key
and a text index, which the agents' search tools need.

A context file starts with front matter that names its kind and its name:

    ---
    kind: table
    name: customers
    ---

    # Table public.customers
    ...

kind is one of table, metric, rule, overview and query. name is lowercase
letters, digits, _ and -, unique across context/. The title is the first
"# " heading. For a table, the rows of the "## Columns" Markdown table
(column, type, meaning) become the document's columns array.

The script writes a mongosh program and runs it in the dash-mongo container
with scripts/mongo_exec.sh. With --js it only writes the program, to a file or
to stdout (-), and connects to nothing.

    python3 scripts/load_context.py
    python3 scripts/load_context.py --js -

Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTEXT = ROOT / "context"
KINDS = ("table", "metric", "rule", "overview", "query")
NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")

# The indexes of each collection: its unique key, then a text index whose
# weights rank a match in a title or name above one in the body.
INDEXES = {
    "context": ("name", {"title": 10, "name": 10, "body": 1}),
    "queries": ("question", {"question": 10, "notes": 3, "sql": 1}),
    "views": ("name", {"name": 10, "purpose": 5, "sql": 1}),
}

PROGRAM = """\
const docs = %(docs)s;
const indexes = %(indexes)s;
const dash = db.getSiblingDB("dash");

// Create an index, or replace one of the same name whose definition changed.
function ensureIndex(coll, keys, options) {
  try {
    coll.createIndex(keys, options);
  } catch (e) {
    if (e.code !== 85 && e.code !== 86) throw e;  // IndexOptionsConflict, IndexKeySpecsConflict
    coll.dropIndex(options.name);
    coll.createIndex(keys, options);
  }
}

for (const [name, [key, weights]] of Object.entries(indexes)) {
  const coll = dash.getCollection(name);
  ensureIndex(coll, { [key]: 1 }, { name: key + "_unique", unique: true });
  const keys = Object.fromEntries(Object.keys(weights).map((k) => [k, "text"]));
  ensureIndex(coll, keys, { name: name + "_text", weights, default_language: "english" });
}

const context = dash.getCollection("context");
let changed = 0;
for (const doc of docs) {
  const r = context.replaceOne({ name: doc.name }, doc, { upsert: true });
  changed += r.modifiedCount + (r.upsertedCount || 0);
}
const removed = context.deleteMany({ name: { $nin: docs.map((d) => d.name) } }).deletedCount;
print(`Context: ${docs.length} documents, ${changed} added or changed, ${removed} removed.`);
"""


def front_matter(path: Path, text: str) -> tuple[dict[str, str], str]:
    """The front matter's keys and the body after it."""
    lines = text.split("\n")
    if lines[0].strip() != "---":
        raise ValueError(f"{path.name}: starts without front matter (---)")
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        raise ValueError(f"{path.name}: the front matter has no closing ---") from None
    meta = {}
    for line in lines[1:end]:
        if line.strip():
            key, sep, value = line.partition(":")
            if not sep:
                raise ValueError(f"{path.name}: front matter line {line!r} is not key: value")
            meta[key.strip()] = value.strip()
    return meta, "\n".join(lines[end + 1 :]).strip() + "\n"


def columns(body: str) -> list[dict[str, str]]:
    """The rows of the Markdown table under "## Columns"."""
    match = re.search(r"^## Columns\n(.*?)(?=^## |\Z)", body, re.M | re.S)
    rows = []
    for line in (match.group(1) if match else "").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 3 or set(cells[0]) <= set("-: ") or cells[0] == "Column":
            continue
        rows.append(
            {"name": cells[0].strip("`"), "type": cells[1], "meaning": " | ".join(cells[2:])}
        )
    return rows


def document(path: Path) -> dict:
    meta, body = front_matter(path, path.read_text(encoding="utf-8"))
    kind, name = meta.get("kind", ""), meta.get("name", "")
    if kind not in KINDS:
        raise ValueError(f"{path.name}: kind must be one of {', '.join(KINDS)}")
    if not NAME.fullmatch(name):
        raise ValueError(f"{path.name}: name must be lowercase letters, digits, _ and -")
    title = next((l[2:].strip() for l in body.splitlines() if l.startswith("# ")), name)
    doc = {"kind": kind, "name": name, "title": title, "body": body, "file": path.name}
    if kind == "table":
        doc["columns"] = columns(body)
        if not doc["columns"]:
            raise ValueError(f"{path.name}: a table needs a ## Columns table")
    return doc


def program() -> str:
    files = sorted(CONTEXT.glob("*.md"))
    if not files:
        raise ValueError(f"no Markdown files in {CONTEXT}")
    docs = [document(f) for f in files]
    seen: dict[str, str] = {}
    for d in docs:
        if d["name"] in seen:
            raise ValueError(f"{d['file']} and {seen[d['name']]} have the same name {d['name']!r}")
        seen[d["name"]] = d["file"]
    return PROGRAM % {
        "docs": json.dumps(docs, ensure_ascii=False, indent=1),
        "indexes": json.dumps(INDEXES),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--js", metavar="FILE", help="write the mongosh program to FILE (- for stdout) and run nothing")
    args = parser.parse_args()
    try:
        js = program()
    except ValueError as exc:
        print(f"context: {exc}", file=sys.stderr)
        return 1
    if args.js == "-":
        sys.stdout.write(js)
        return 0
    if args.js:
        Path(args.js).write_text(js, encoding="utf-8")
        return 0
    return subprocess.run([str(ROOT / "scripts" / "mongo_exec.sh")], input=js, text=True).returncode


if __name__ == "__main__":
    sys.exit(main())
