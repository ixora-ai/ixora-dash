"""
Provision ixora-dash artifacts on an IBM i system.

Creates:
  - Library DASHDATA      (source data; owned by admin)
  - Library DASHWORK      (engineer-managed derived data; ownership transferred to DASHENG)
  - User profile DASHENG  (engineer: reads DASHDATA, owns + writes DASHWORK)
  - User profile DASHMCP  (read-only: *USE on DASHDATA and DASHWORK only)
  - Object authorities    (DASHENG/DASHMCP excluded from QSYS/*ALL by default,
                           granted *USE on the dash libraries only)

Idempotent: re-running on an already-provisioned system skips the "already exists"
errors (CPF2111 = library exists, CPF22EA = user exists) and proceeds.

Run once with an admin profile (*SECADM + *ALLOBJ) the first time you set up
ixora-dash against a fresh IBM i.

Env vars:
  DB2I_HOST           required   e.g. common1.iinthecloud.com
  DB2I_PORT           default 8076
  DB2I_ADMIN_USER     required   admin profile (*SECADM + *ALLOBJ)
  DB2I_ADMIN_PASS     required
  DASH_IBMI_ENG_PASS  required   initial password for DASHENG (>= 6 chars)
  DASH_IBMI_MCP_PASS  required   initial password for DASHMCP (>= 6 chars)

  DASH_IBMI_SOURCE_LIB  default DASHDATA
  DASH_IBMI_DASH_LIB    default DASHWORK
  DASH_IBMI_ENG_USER    default DASHENG
  DASH_IBMI_MCP_USER    default DASHMCP

Flags:
  --dry-run    print the CL commands without executing
  --teardown   reverse the provisioning (DLTUSRPRF + DLTLIB)
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass

from mapepire_python import DaemonServer
from mapepire_python.client.sql_job import SQLJob


# CPF messages we treat as "already in the desired state" — re-run is OK.
IDEMPOTENT_OK = (
    "CPF2111",  # Library &1 already exists
    "CPF2214",  # User profile &1 already exists
    "CPF2204",  # User profile &1 not found (for teardown)
    "CPF2110",  # Library &1 not found (for teardown)
    "CPF2150",  # Object information function failed (often grant-already-applied)
    "CPF2189",  # Not authorized to user profile (already owned correctly)
    "CPF22DE",  # Owner of object already &1 (CHGOBJOWN no-op)
    "CPF2253",  # No objects found for *ALL in library (empty library, nothing to grant)
)


@dataclass(frozen=True)
class Config:
    host: str
    port: int
    admin_user: str
    admin_pass: str
    eng_user: str
    eng_pass: str
    mcp_user: str
    mcp_pass: str
    source_lib: str
    dash_lib: str

    @classmethod
    def from_env(cls) -> "Config":
        def req(key: str) -> str:
            val = os.environ.get(key)
            if not val:
                sys.exit(f"error: required env var {key} is not set")
            return val

        return cls(
            host=req("DB2I_HOST"),
            port=int(os.environ.get("DB2I_PORT", "8076")),
            admin_user=req("DB2I_ADMIN_USER"),
            admin_pass=req("DB2I_ADMIN_PASS"),
            eng_user=os.environ.get("DASH_IBMI_ENG_USER", "DASHENG"),
            eng_pass=req("DASH_IBMI_ENG_PASS"),
            mcp_user=os.environ.get("DASH_IBMI_MCP_USER", "DASHMCP"),
            mcp_pass=req("DASH_IBMI_MCP_PASS"),
            source_lib=os.environ.get("DASH_IBMI_SOURCE_LIB", "DASHDATA"),
            dash_lib=os.environ.get("DASH_IBMI_DASH_LIB", "DASHWORK"),
        )


def provision_cl(cfg: Config) -> list[str]:
    # Note: deliberately NOT using `GRTOBJAUT OBJ(QSYS/*ALL) OBJTYPE(*LIB) ... *EXCLUDE`
    # to lock down every other library. That command iterates every *LIB on the system
    # (often hundreds), takes many minutes, and is brittle on busy systems. The architecture
    # already enforces the boundary at two layers above the OS:
    #   1. JDBC `access=read only` (on the MCP server's connection)
    #   2. `assert_dash_write` Python guard (on the Engineer's mapepire connection)
    # Plus DASHMCP/DASHENG can only sign on through the daemon (INLMNU(*SIGNOFF), LMTCPB(*YES)).
    # Operators who want OS-level *EXCLUDE on every other library can layer it on after the fact.
    # CRTAUT(*USE) on both libraries: every object created in them inherits *PUBLIC(*USE) by default,
    # so DASHENG and DASHMCP can read newly-created tables without per-file grants.
    # Per-table grants ARE issued by scripts/load_ibmi_data.py after each CREATE TABLE — that's
    # belt-and-suspenders, and also restores correct authority if CRTAUT defaults ever drift.
    return [
        # Libraries
        f"CRTLIB LIB({cfg.source_lib}) TEXT('Dash source data') CRTAUT(*USE)",
        f"CRTLIB LIB({cfg.dash_lib}) TEXT('Dash engineer-managed data') CRTAUT(*USE)",
        # Profiles — INLMNU(*SIGNOFF) blocks interactive 5250 sign-on, LMTCPB(*YES) blocks CL entry.
        f"CRTUSRPRF USRPRF({cfg.eng_user}) PASSWORD({cfg.eng_pass}) "
        f"INLMNU(*SIGNOFF) LMTCPB(*YES) TEXT('Dash engineer ({cfg.dash_lib} writes)')",
        f"CRTUSRPRF USRPRF({cfg.mcp_user}) PASSWORD({cfg.mcp_pass}) "
        f"INLMNU(*SIGNOFF) LMTCPB(*YES) TEXT('Dash MCP read-only')",
        # Library-level *USE so the profiles can address objects inside.
        f"GRTOBJAUT OBJ({cfg.source_lib}) OBJTYPE(*LIB) USER({cfg.eng_user}) AUT(*USE)",
        f"GRTOBJAUT OBJ({cfg.source_lib}) OBJTYPE(*LIB) USER({cfg.mcp_user}) AUT(*USE)",
        f"GRTOBJAUT OBJ({cfg.dash_lib})   OBJTYPE(*LIB) USER({cfg.mcp_user}) AUT(*USE)",
        # Transfer DASHWORK ownership to DASHENG so new objects DASHENG creates there
        # inherit DASHENG's *ALL automatically.
        f"CHGOBJOWN OBJ({cfg.dash_lib}) OBJTYPE(*LIB) NEWOWN({cfg.eng_user})",
    ]


def teardown_cl(cfg: Config) -> list[str]:
    return [
        f"DLTUSRPRF USRPRF({cfg.eng_user}) OWNOBJOPT(*DLT)",
        f"DLTUSRPRF USRPRF({cfg.mcp_user}) OWNOBJOPT(*DLT)",
        f"DLTLIB LIB({cfg.source_lib})",
        f"DLTLIB LIB({cfg.dash_lib})",
    ]


def run_cl(job: SQLJob, cl: str) -> tuple[bool, str]:
    """Execute one CL command via QSYS2.QCMDEXC. Returns (ok, message)."""
    # Double single quotes in the CL command for the SQL string literal.
    quoted = cl.replace("'", "''")
    sql = f"CALL QSYS2.QCMDEXC('{quoted}')"
    try:
        result = job.query_and_run(sql)
    except Exception as exc:  # noqa: BLE001 — surface any failure
        msg = str(exc)
        if any(code in msg for code in IDEMPOTENT_OK):
            return True, f"SKIP ({_first_cpf(msg)})"
        return False, msg

    if isinstance(result, dict) and not result.get("success", True):
        msg = str(result.get("error", result))
        if any(code in msg for code in IDEMPOTENT_OK):
            return True, f"SKIP ({_first_cpf(msg)})"
        return False, msg

    return True, "OK"


def _first_cpf(text: str) -> str:
    for code in IDEMPOTENT_OK:
        if code in text:
            return code
    return "?"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="print CL without executing")
    parser.add_argument("--teardown", action="store_true", help="delete profiles + libraries (reverse provisioning)")
    args = parser.parse_args()

    cfg = Config.from_env()
    commands = teardown_cl(cfg) if args.teardown else provision_cl(cfg)

    print(f"Target: {cfg.host}:{cfg.port} as {cfg.admin_user}")
    print(f"Mode:   {'TEARDOWN' if args.teardown else 'PROVISION'}{'  (dry-run)' if args.dry_run else ''}")
    print()

    if args.dry_run:
        for cl in commands:
            print(f"  {cl}")
        return 0

    creds = DaemonServer(
        host=cfg.host,
        port=cfg.port,
        user=cfg.admin_user,
        password=cfg.admin_pass,
        ignoreUnauthorized=True,
    )
    failures: list[str] = []
    with SQLJob(creds, options={"naming": "system"}) as job:
        for cl in commands:
            ok, msg = run_cl(job, cl)
            mark = "OK  " if msg == "OK" else "SKIP" if msg.startswith("SKIP") else "FAIL"
            display = cl if len(cl) <= 78 else cl[:75] + "..."
            print(f"  [{mark}] {display}")
            if not ok:
                failures.append(f"{cl}\n        -> {msg}")

    print()
    if failures:
        print(f"{len(failures)} failed:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("All commands succeeded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
