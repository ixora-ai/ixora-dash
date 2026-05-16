#!/usr/bin/env python3
"""
Probe what JDBC ``access=read only`` actually blocks on Db2 for i.

Runs the same battery of statements through two mapepire connections:

    Control     — no access= option (driver default: access=all)
    Read-only   — opts={"access": "read only"}

and prints a side-by-side table. Useful for verifying your assumptions
about the MCP server's read-only posture before relying on it for security.

Usage:
    DB2I_HOST=common1.iinthecloud.com \\
    DB2I_USER=ashedivy \\
    DB2I_PASS=... \\
    python scripts/probe_jdbc_readonly.py

    # Optional: override the scratch library/table the probe writes to
    DB2I_PROBE_LIB=QTEMP  python scripts/probe_jdbc_readonly.py

The probe uses QTEMP by default — it's a per-job library that's discarded
when the connection closes, so nothing persists. The DDL/DML probes that
the read-only connection rejects never make it to the server; the ones the
control connection accepts get cleaned up automatically.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass

from mapepire_python import DaemonServer
from mapepire_python.client.sql_job import SQLJob


# ---------------------------------------------------------------------------
# Statements to probe
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Probe:
    name: str
    sql: str
    # 'read' = pure SELECT/VALUES; 'write' = DDL/DML; 'mixed' = CALL etc.
    kind: str


def probes(lib: str, tbl: str) -> list[Probe]:
    return [
        # ── pure reads ─────────────────────────────────────────────────────
        Probe("SELECT  (catalog)", "SELECT COUNT(*) FROM SYSIBM.SYSDUMMY1", "read"),
        Probe("VALUES",            "VALUES CURRENT_TIMESTAMP",              "read"),
        Probe("WITH...SELECT",     "WITH X AS (VALUES 1) SELECT * FROM X",  "read"),

        # ── DDL ────────────────────────────────────────────────────────────
        Probe(f"CREATE TABLE",   f"CREATE TABLE {lib}.{tbl} (ID INTEGER)",            "write"),
        Probe(f"CREATE VIEW",    f"CREATE VIEW  {lib}.{tbl}_V AS SELECT 1 AS ID FROM SYSIBM.SYSDUMMY1", "write"),
        Probe(f"ALTER TABLE",    f"ALTER TABLE  {lib}.{tbl} ADD COLUMN N VARCHAR(10)", "write"),
        Probe(f"DROP VIEW",      f"DROP VIEW    {lib}.{tbl}_V",                       "write"),
        Probe(f"DROP TABLE",     f"DROP TABLE   {lib}.{tbl}",                         "write"),

        # ── DML ────────────────────────────────────────────────────────────
        Probe("INSERT",          f"INSERT INTO  {lib}.{tbl} (ID) VALUES (1)",         "write"),
        Probe("UPDATE",          f"UPDATE       {lib}.{tbl} SET ID = 2 WHERE ID = 1", "write"),
        Probe("DELETE",          f"DELETE FROM  {lib}.{tbl} WHERE ID = 2",            "write"),
        Probe("TRUNCATE",        f"TRUNCATE     {lib}.{tbl}",                         "write"),
        Probe("MERGE",           f"MERGE INTO   {lib}.{tbl} AS T USING (VALUES 1) S(X) ON T.ID=S.X WHEN NOT MATCHED THEN INSERT (ID) VALUES (S.X)", "write"),

        # ── DCL / catalog ──────────────────────────────────────────────────
        Probe("GRANT",           f"GRANT SELECT ON {lib}.{tbl} TO PUBLIC",            "write"),
        Probe("COMMENT ON",      f"COMMENT ON TABLE {lib}.{tbl} IS 'probe'",          "write"),

        # ── procedural / mixed ─────────────────────────────────────────────
        # QCMDEXC runs ANY CL — the canonical 'looks like a CALL, is actually a write'
        # case. Worth seeing whether access=read only catches it.
        Probe("CALL QCMDEXC (CL)",
              f"CALL QSYS2.QCMDEXC('CRTLIB LIB({lib}_X) TEXT(''probe lib'')')", "mixed"),

        # SET TRANSACTION — session-level, not a row-changer. Useful sanity check.
        Probe("SET TRANSACTION",
              "SET TRANSACTION ISOLATION LEVEL READ COMMITTED", "mixed"),
    ]


# ---------------------------------------------------------------------------
# Probe runner
# ---------------------------------------------------------------------------
@dataclass
class Outcome:
    ok: bool
    detail: str   # error message or short 'OK'

    @classmethod
    def passed(cls) -> "Outcome":
        return cls(ok=True, detail="OK")

    @classmethod
    def rejected(cls, msg: str) -> "Outcome":
        return cls(ok=False, detail=msg)


def run_probe(job: SQLJob, probe: Probe) -> Outcome:
    try:
        result = job.query_and_run(probe.sql)
    except Exception as exc:  # noqa: BLE001
        return Outcome.rejected(_short(str(exc)))
    if isinstance(result, dict) and not result.get("success", True):
        return Outcome.rejected(_short(str(result.get("error", result))))
    return Outcome.passed()


def _short(msg: str) -> str:
    """Trim noisy error wrappers down to the meaningful bit."""
    # mapepire wraps server errors like:
    #   "Failed to run query: {'error': '[SQL...] ...', 'sql_state': '...', ...}"
    if "[SQL" in msg:
        start = msg.index("[SQL")
        end = msg.find(".", start)
        if end != -1:
            return msg[start:end + 1].strip()
    if msg.startswith("Failed to run query: "):
        msg = msg[len("Failed to run query: ") :]
    return msg[:90] + ("…" if len(msg) > 90 else "")


def run_battery(label: str, creds: DaemonServer, opts: dict, lib: str, tbl: str) -> list[tuple[Probe, Outcome]]:
    print(f"\n── {label} ──  opts={opts or '{}'}")
    results: list[tuple[Probe, Outcome]] = []
    with SQLJob(creds, options=opts) as job:
        for p in probes(lib, tbl):
            results.append((p, run_probe(job, p)))
    return results


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def print_table(control: list[tuple[Probe, Outcome]], readonly: list[tuple[Probe, Outcome]]) -> None:
    name_w = max(len(p.name) for p, _ in control)
    print()
    print(f"  {'Statement':<{name_w}}  {'kind':<5}  {'control':<8}  {'access=read only':<18}  notes")
    print(f"  {'-' * name_w}  {'-' * 5}  {'-' * 8}  {'-' * 18}  {'-' * 40}")
    for (p, ctrl), (_, ro) in zip(control, readonly):
        ctrl_mark = "PASS  " if ctrl.ok else "FAIL  "
        ro_mark = "PASS  " if ro.ok else "BLOCK "
        # The "notes" column shows the read-only side's error message — the
        # interesting half of the story. Control errors are shown only when
        # control also failed (rare: catalog SELECT failures, etc.).
        if not ctrl.ok:
            note = f"control: {ctrl.detail}"
        elif not ro.ok:
            note = ro.detail
        else:
            note = ""
        print(f"  {p.name:<{name_w}}  {p.kind:<5}  {ctrl_mark:<8}  {ro_mark:<18}  {note}")


def summary(readonly: list[tuple[Probe, Outcome]]) -> None:
    by_kind: dict[str, list[tuple[Probe, Outcome]]] = {}
    for p, o in readonly:
        by_kind.setdefault(p.kind, []).append((p, o))
    print()
    for kind in ("read", "write", "mixed"):
        items = by_kind.get(kind, [])
        if not items:
            continue
        allowed = sum(1 for _, o in items if o.ok)
        print(f"  {kind:<6}  {allowed}/{len(items)} allowed under access=read only")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> int:
    def req(key: str) -> str:
        val = os.environ.get(key)
        if not val:
            sys.exit(f"error: required env var {key} is not set")
        return val

    creds = DaemonServer(
        host=req("DB2I_HOST"),
        port=int(os.environ.get("DB2I_PORT", "8076")),
        user=req("DB2I_USER"),
        password=req("DB2I_PASS"),
        ignoreUnauthorized=True,
    )
    lib = os.environ.get("DB2I_PROBE_LIB", "QTEMP")
    tbl = "JDBC_PROBE"

    print(f"Probing {creds.host}:{creds.port} as {creds.user}")
    print(f"Scratch table: {lib}.{tbl}  (QTEMP is per-job; nothing persists)")

    control = run_battery("CONTROL (default access=all)", creds, opts={"naming": "system"}, lib=lib, tbl=tbl)
    # Run the battery a SECOND time under access=read only. The control run
    # above may have left QTEMP.JDBC_PROBE behind; that's fine — the read-only
    # connection runs in its own job with its own QTEMP, so it sees an empty
    # scratch library.
    readonly = run_battery(
        "READ-ONLY (opts: access=read only)",
        creds,
        opts={"naming": "system", "access": "read only"},
        lib=lib,
        tbl=tbl,
    )

    print_table(control, readonly)
    summary(readonly)

    # Exit code reflects whether *any* write probe slipped past read-only —
    # 0 means "read-only worked exactly as expected" (all writes blocked).
    leaked = [p for p, o in readonly if p.kind == "write" and o.ok]
    print()
    if leaked:
        print(f"WARNING: {len(leaked)} write statement(s) slipped past access=read only:")
        for p in leaked:
            print(f"   - {p.name}")
        return 1
    print("All write statements blocked. access=read only is doing its job.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
