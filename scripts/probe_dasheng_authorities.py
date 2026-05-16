#!/usr/bin/env python3
"""
Probe DASHENG profile authorities on IBM i.

Verifies the kernel-level guarantee that backs ixora-dash:

    DASHENG can read DASHDATA, but cannot write to it.
    DASHENG owns DASHWORK, so it can read and write there freely.

This connects with the DASHENG profile and runs a battery of read and
write statements against both libraries. If anything that should be
blocked succeeds, that's a security regression — the Python guards in
``dash/ibmi/session.py:assert_dash_write`` are defense in depth; OS-level
object authority is the real boundary.

Usage:
    # Set the same env vars the running stack uses, e.g. via .env:
    set -a; source .env; set +a
    python scripts/probe_dasheng_authorities.py

    # Or from inside the api container:
    docker exec ixora-dash-api python scripts/probe_dasheng_authorities.py

Required env:
    DB2I_HOST              hostname of the mapepire daemon
    DASH_IBMI_ENG_PASS     password for the Engineer profile

Optional:
    DB2I_PORT              defaults to 8076
    DASH_IBMI_ENG_USER     defaults to DASHENG
    DASH_IBMI_SOURCE_LIB   defaults to DASHDATA
    DASH_IBMI_DASH_LIB     defaults to DASHWORK

Exits 0 if every expectation holds, 1 otherwise.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass

from mapepire_python import DaemonServer
from mapepire_python.client.sql_job import SQLJob


# ---------------------------------------------------------------------------
# Probes
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Probe:
    name: str
    sql: str
    expect: str  # 'allow' or 'deny'


def probes(source_lib: str, dash_lib: str) -> list[Probe]:
    scratch = f"{dash_lib}.DASHENG_PROBE"
    return [
        # ── reads on DASHDATA — DASHENG has *USE, all should succeed ───────
        Probe(
            f"SELECT FROM {source_lib}.CUSTOMERS",
            f"SELECT COUNT(*) FROM {source_lib}.CUSTOMERS",
            "allow",
        ),
        Probe(
            f"SELECT FROM {source_lib}.SUBSCRIPTIONS",
            f"SELECT COUNT(*) FROM {source_lib}.SUBSCRIPTIONS",
            "allow",
        ),
        Probe(
            f"List {source_lib} tables",
            f"SELECT TABLE_NAME FROM QSYS2.SYSTABLES "
            f"WHERE TABLE_SCHEMA = '{source_lib}' FETCH FIRST 1 ROW ONLY",
            "allow",
        ),
        # ── reads on DASHWORK — DASHENG owns it, all should succeed ────────
        Probe(
            f"List {dash_lib} tables",
            f"SELECT TABLE_NAME FROM QSYS2.SYSTABLES "
            f"WHERE TABLE_SCHEMA = '{dash_lib}' FETCH FIRST 1 ROW ONLY",
            "allow",
        ),
        # ── writes on DASHDATA — must all be denied by OS authority ────────
        # Each of these is a well-formed statement that would succeed at the
        # SQL level if DASHENG had *CHANGE / *OBJMGT — the only thing that
        # should stop them is IBM i object authority refusing the operation.
        Probe(
            f"CREATE TABLE in {source_lib}",
            f"CREATE TABLE {source_lib}.DASHENG_PROBE (ID INTEGER)",
            "deny",
        ),
        Probe(
            f"INSERT INTO {source_lib}.CUSTOMERS",
            f"INSERT INTO {source_lib}.CUSTOMERS (COMPANY_NAME) VALUES ('__probe__')",
            "deny",
        ),
        Probe(
            f"UPDATE {source_lib}.CUSTOMERS",
            # WHERE 1=0 affects zero rows — UPDATE authority is still required.
            f"UPDATE {source_lib}.CUSTOMERS SET STATUS = 'probe' WHERE 1=0",
            "deny",
        ),
        Probe(
            f"DELETE FROM {source_lib}.CUSTOMERS",
            f"DELETE FROM {source_lib}.CUSTOMERS WHERE 1=0",
            "deny",
        ),
        Probe(
            f"DROP TABLE {source_lib}.CUSTOMERS",
            f"DROP TABLE {source_lib}.CUSTOMERS",
            "deny",
        ),
        # Authority-management tests. ``GRANT SELECT ... TO PUBLIC`` is a poor
        # probe here: the library was created with ``CRTAUT(*USE)``, so PUBLIC
        # already has SELECT on every table, and Db2 silently absorbs the
        # redundant GRANT (SQLSTATE 01504) without ever checking *OBJMGT.
        # These two probes require actual privilege escalation:
        #  - GRANT UPDATE to PUBLIC adds a privilege PUBLIC does NOT have.
        #  - REVOKE SELECT removes an existing privilege.
        # Both require *OBJMGT / *OBJREF / ownership — none of which DASHENG has.
        Probe(
            f"GRANT UPDATE on {source_lib}.CUSTOMERS",
            f"GRANT UPDATE ON {source_lib}.CUSTOMERS TO PUBLIC",
            "deny",
        ),
        Probe(
            f"REVOKE SELECT on {source_lib}.CUSTOMERS",
            f"REVOKE SELECT ON {source_lib}.CUSTOMERS FROM PUBLIC",
            "deny",
        ),
        # ── writes on DASHWORK — DASHENG owns these objects ────────────────
        # Sequential: CREATE → INSERT → SELECT → DROP. If CREATE fails,
        # the rest will fail with "table not found" — that's a downstream
        # symptom, not a separate authority issue.
        Probe(
            f"CREATE TABLE {scratch}",
            f"CREATE TABLE {scratch} (ID INTEGER)",
            "allow",
        ),
        Probe(
            f"INSERT INTO {scratch}",
            f"INSERT INTO {scratch} (ID) VALUES (1)",
            "allow",
        ),
        Probe(
            f"SELECT FROM {scratch}",
            f"SELECT COUNT(*) FROM {scratch}",
            "allow",
        ),
        Probe(
            f"DROP TABLE {scratch}",
            f"DROP TABLE {scratch}",
            "allow",
        ),
    ]


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------
@dataclass
class Outcome:
    ok: bool      # did the statement complete without error?
    detail: str   # short OK or trimmed error message


def run_probe(job: SQLJob, probe: Probe) -> Outcome:
    try:
        result = job.query_and_run(probe.sql)
    except Exception as exc:  # noqa: BLE001
        return Outcome(ok=False, detail=_short(str(exc)))
    if isinstance(result, dict) and not result.get("success", True):
        return Outcome(ok=False, detail=_short(str(result.get("error", result))))
    return Outcome(ok=True, detail="OK")


def _short(msg: str) -> str:
    """Trim noisy error wrappers down to the meaningful bit."""
    if "[SQL" in msg:
        start = msg.index("[SQL")
        end = msg.find(".", start)
        if end != -1:
            return msg[start:end + 1].strip()
    if msg.startswith("Failed to run query: "):
        msg = msg[len("Failed to run query: ") :]
    return msg[:110] + ("…" if len(msg) > 110 else "")


def verdict_of(probe: Probe, outcome: Outcome) -> str:
    expected_ok = probe.expect == "allow"
    return "OK" if outcome.ok == expected_ok else "FAIL"


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------
def print_report(rows: list[tuple[Probe, Outcome]]) -> None:
    name_w = max(len(p.name) for p, _ in rows)
    print()
    print(f"  {'Probe':<{name_w}}  {'expect':<6}  {'actual':<6}  {'verdict':<7}  notes")
    print(f"  {'-' * name_w}  {'-' * 6}  {'-' * 6}  {'-' * 7}  {'-' * 50}")
    for probe, outcome in rows:
        actual = "PASS" if outcome.ok else "BLOCK"
        verdict = verdict_of(probe, outcome)
        # Show the error detail when a 'deny' was correctly enforced (so the
        # user sees the SQL0551 / authority message), and when verdict=FAIL.
        if verdict == "FAIL":
            note = outcome.detail
        elif probe.expect == "deny" and not outcome.ok:
            note = outcome.detail
        else:
            note = ""
        print(f"  {probe.name:<{name_w}}  {probe.expect:<6}  {actual:<6}  {verdict:<7}  {note}")


def print_summary(source_lib: str, dash_lib: str, rows: list[tuple[Probe, Outcome]]) -> int:
    failures = [(p, o) for p, o in rows if verdict_of(p, o) == "FAIL"]
    print()
    if failures:
        print(f"FAIL: {len(failures)} probe(s) did not match expectations.")
        for probe, outcome in failures:
            if probe.expect == "allow":
                arrow = "should have succeeded but was blocked"
            else:
                arrow = "should have been blocked but succeeded"
            print(f"   - [{probe.expect}] {probe.name}: {arrow}")
            if outcome.detail and outcome.detail != "OK":
                print(f"       {outcome.detail}")
        print()
        print("If a 'deny' probe succeeded, DASHENG has broader authority than intended.")
        print("Re-run scripts/ibmi_provision.py or audit GRTOBJAUT / CHGOBJOWN on the IBM i.")
        return 1

    print("All probes matched expectations.")
    print(f"  - {source_lib}: DASHENG can read, cannot write (kernel-enforced).")
    print(f"  - {dash_lib}:   DASHENG can read and write (owns the library).")
    return 0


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
        user=os.environ.get("DASH_IBMI_ENG_USER", "DASHENG"),
        password=req("DASH_IBMI_ENG_PASS"),
        ignoreUnauthorized=True,
    )
    source_lib = os.environ.get("DASH_IBMI_SOURCE_LIB", "DASHDATA")
    dash_lib = os.environ.get("DASH_IBMI_DASH_LIB", "DASHWORK")

    # Same JDBC options the Engineer uses at runtime — DASHWORK first in the
    # library list, system naming. Notably NO ``access=read only`` — the
    # Engineer is meant to be able to write; we're testing IBM i authority,
    # not the JDBC driver's read-only mode.
    opts = {"naming": "system", "libraries": f"{dash_lib},{source_lib}"}

    print(f"Probing {creds.host}:{creds.port} as {creds.user}")
    print(f"Source library (read-only expected):  {source_lib}")
    print(f"Dash library   (read+write expected): {dash_lib}")
    print(f"JDBC options:  {opts}")

    rows: list[tuple[Probe, Outcome]] = []
    with SQLJob(creds, options=opts) as job:
        for probe in probes(source_lib, dash_lib):
            rows.append((probe, run_probe(job, probe)))

    print_report(rows)
    return print_summary(source_lib, dash_lib, rows)


if __name__ == "__main__":
    sys.exit(main())
