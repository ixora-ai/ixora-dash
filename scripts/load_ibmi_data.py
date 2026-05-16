"""
Generate SaaS sample data and load it into IBM i (Db2 for i).

Replaces agno-dev/dash's scripts/generate_data.py PostgreSQL write path with
mapepire-python bulk inserts into the DASHDATA library. The `generate()`
function is reused verbatim from scripts/generate_data.py — only the write
step is different.

Per-table object authorities (DASHENG + DASHMCP *USE) are granted after each
CREATE TABLE so the runtime profiles can read every newly-loaded table without
relying on *PUBLIC defaults.

Usage:
    python scripts/load_ibmi_data.py             # generate and load (seed=42)
    python scripts/load_ibmi_data.py --seed 99   # different seed
    python scripts/load_ibmi_data.py --drop      # drop tables first
    python scripts/load_ibmi_data.py --grants-only  # re-run only per-table GRTOBJAUT (after schema changes)

Env vars:
    DB2I_HOST           required   IBM i hostname
    DB2I_PORT           default 8076
    DB2I_ADMIN_USER     required   loader profile (needs *CHANGE on DASHDATA)
    DB2I_ADMIN_PASS     required
    DASH_IBMI_SOURCE_LIB  default DASHDATA
    DASH_IBMI_ENG_USER    default DASHENG  (gets *USE on every table)
    DASH_IBMI_MCP_USER    default DASHMCP  (gets *USE on every table)
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Iterable

import pandas as pd

from mapepire_python import DaemonServer
from mapepire_python.client.sql_job import SQLJob

# Reuse the generator from agno-dev/dash unchanged. The repo root is on sys.path
# whether this is invoked as `python scripts/load_ibmi_data.py` (parent dir is auto-added
# when run from the repo root) or `python -m scripts.load_ibmi_data`.
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
from scripts.generate_data import generate  # noqa: E402


# ---------------------------------------------------------------------------
# Per-table schema (column name, Db2 for i type, nullable)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Col:
    name: str          # uppercase identifier (long SQL name)
    type: str          # Db2 for i SQL type string
    nullable: bool = False

    @property
    def base_type(self) -> str:
        """Strip nullability + size for DATE/TIMESTAMP detection."""
        return self.type.strip().split()[0].upper()


# IBM i system object names are capped at 10 characters; SQL names longer than
# that get auto-generated truncated system names like SUBSC00001 which CL commands
# (GRTOBJAUT, etc.) can't address predictably. Declaring a `FOR SYSTEM NAME` on
# CREATE TABLE pins a predictable short alias.
SYSTEM_NAMES: dict[str, str] = {
    "CUSTOMERS":       "CUSTOMERS",   # 9 chars, fits as-is
    "INVOICES":        "INVOICES",    # 8 chars
    "PLAN_CHANGES":    "PLANCHGS",
    "SUBSCRIPTIONS":   "SUBSCR",
    "USAGE_METRICS":   "USAGE",
    "SUPPORT_TICKETS": "TICKETS",
}

# IBM-i conventional uppercase identifiers throughout.
# Column order matches the DataFrame keys produced by generate().
TABLES: dict[str, list[Col]] = {
    "CUSTOMERS": [
        Col("ID",           "INTEGER NOT NULL"),
        Col("COMPANY_NAME", "VARCHAR(80) NOT NULL"),
        Col("INDUSTRY",     "VARCHAR(40) NOT NULL"),
        Col("COMPANY_SIZE", "VARCHAR(20) NOT NULL"),
        Col("COUNTRY",      "VARCHAR(4)  NOT NULL"),
        Col("SIGNUP_DATE",  "DATE        NOT NULL"),
        Col("SOURCE",       "VARCHAR(20) NOT NULL"),
        Col("STATUS",       "VARCHAR(20) NOT NULL"),
    ],
    "SUBSCRIPTIONS": [
        Col("ID",                  "INTEGER       NOT NULL"),
        Col("CUSTOMER_ID",         "INTEGER       NOT NULL"),
        Col("PLAN",                "VARCHAR(20)   NOT NULL"),
        Col("MRR",                 "DECIMAL(12,2) NOT NULL"),
        Col("SEATS",               "INTEGER       NOT NULL"),
        Col("BILLING_CYCLE",       "VARCHAR(10)   NOT NULL"),
        Col("STARTED_AT",          "TIMESTAMP     NOT NULL"),
        Col("ENDED_AT",            "TIMESTAMP",            nullable=True),
        Col("STATUS",              "VARCHAR(20)   NOT NULL"),
        Col("CANCELLATION_REASON", "VARCHAR(40)",          nullable=True),
    ],
    "PLAN_CHANGES": [
        Col("ID",            "INTEGER       NOT NULL"),
        Col("CUSTOMER_ID",   "INTEGER       NOT NULL"),
        Col("PREVIOUS_PLAN", "VARCHAR(20)   NOT NULL"),
        Col("NEW_PLAN",      "VARCHAR(20)",           nullable=True),
        Col("PREVIOUS_MRR",  "DECIMAL(12,2) NOT NULL"),
        Col("NEW_MRR",       "DECIMAL(12,2) NOT NULL"),
        Col("CHANGE_TYPE",   "VARCHAR(20)   NOT NULL"),
        Col("CHANGED_AT",    "TIMESTAMP     NOT NULL"),
    ],
    "INVOICES": [
        Col("ID",              "INTEGER       NOT NULL"),
        Col("CUSTOMER_ID",     "INTEGER       NOT NULL"),
        Col("SUBSCRIPTION_ID", "INTEGER       NOT NULL"),
        Col("AMOUNT",          "DECIMAL(14,2) NOT NULL"),
        Col("CURRENCY",        "VARCHAR(4)    NOT NULL"),
        Col("STATUS",          "VARCHAR(20)   NOT NULL"),
        Col("ISSUED_AT",       "TIMESTAMP     NOT NULL"),
        Col("PAID_AT",         "TIMESTAMP",            nullable=True),
        Col("PERIOD_START",    "DATE          NOT NULL"),
        Col("PERIOD_END",      "DATE          NOT NULL"),
    ],
    "USAGE_METRICS": [
        Col("ID",                  "INTEGER       NOT NULL"),
        Col("CUSTOMER_ID",         "INTEGER       NOT NULL"),
        Col("METRIC_DATE",         "DATE          NOT NULL"),
        Col("API_CALLS",           "INTEGER       NOT NULL"),
        Col("ACTIVE_USERS",        "INTEGER       NOT NULL"),
        Col("STORAGE_MB",          "DECIMAL(12,2) NOT NULL"),
        Col("REPORTS_GENERATED",   "INTEGER       NOT NULL"),
        Col("INTEGRATIONS_ACTIVE", "INTEGER       NOT NULL"),
    ],
    "SUPPORT_TICKETS": [
        Col("ID",                 "INTEGER     NOT NULL"),
        Col("CUSTOMER_ID",        "INTEGER     NOT NULL"),
        Col("PRIORITY",           "VARCHAR(10) NOT NULL"),
        Col("CATEGORY",           "VARCHAR(20) NOT NULL"),
        Col("STATUS",             "VARCHAR(20) NOT NULL"),
        Col("CREATED_AT",         "TIMESTAMP   NOT NULL"),
        Col("RESOLVED_AT",        "TIMESTAMP",          nullable=True),
        Col("SATISFACTION_SCORE", "SMALLINT",           nullable=True),
    ],
}


# DataFrame column → IBM i column name (lowercase generator → uppercase target).
# Insert order matches TABLES; the loader pulls each DataFrame's columns in this order.
DF_COLUMNS: dict[str, list[str]] = {
    "CUSTOMERS":        ["id", "company_name", "industry", "company_size", "country", "signup_date", "source", "status"],
    "SUBSCRIPTIONS":    ["id", "customer_id", "plan", "mrr", "seats", "billing_cycle", "started_at", "ended_at", "status", "cancellation_reason"],
    "PLAN_CHANGES":     ["id", "customer_id", "previous_plan", "new_plan", "previous_mrr", "new_mrr", "change_type", "changed_at"],
    "INVOICES":         ["id", "customer_id", "subscription_id", "amount", "currency", "status", "issued_at", "paid_at", "period_start", "period_end"],
    "USAGE_METRICS":    ["id", "customer_id", "metric_date", "api_calls", "active_users", "storage_mb", "reports_generated", "integrations_active"],
    "SUPPORT_TICKETS":  ["id", "customer_id", "priority", "category", "status", "created_at", "resolved_at", "satisfaction_score"],
}

# DataFrame name in generate()'s return → target table name.
DF_TO_TABLE: dict[str, str] = {
    "customers":       "CUSTOMERS",
    "subscriptions":   "SUBSCRIPTIONS",
    "plan_changes":    "PLAN_CHANGES",
    "invoices":        "INVOICES",
    "usage_metrics":   "USAGE_METRICS",
    "support_tickets": "SUPPORT_TICKETS",
}

# Drop order respects foreign-key-style dependencies (children first).
DROP_ORDER = ["USAGE_METRICS", "SUPPORT_TICKETS", "INVOICES", "PLAN_CHANGES", "SUBSCRIPTIONS", "CUSTOMERS"]

BATCH_SIZE = 100   # rows per INSERT statement


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _ddl(lib: str, table: str) -> str:
    cols = ",\n  ".join(f"{c.name:<22} {c.type}" for c in TABLES[table])
    sysname = SYSTEM_NAMES[table]
    # SQL7029: FOR SYSTEM NAME is only valid when the SQL name differs from the
    # system name. For short names (<= 10 chars), the SQL name *is* the system name.
    sysname_clause = f" FOR SYSTEM NAME {sysname}" if sysname != table else ""
    return f"CREATE TABLE {lib}.{table}{sysname_clause} (\n  {cols}\n)"


def _serialize(value: Any) -> Any:
    """Convert pandas/Python values into JSON-safe primitives for mapepire."""
    if value is None:
        return None
    if pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime().isoformat(sep=" ", timespec="seconds")
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="seconds")
    if isinstance(value, date):
        return value.isoformat()
    # int / float / str / bool pass through
    return value


def _placeholder(col: Col) -> str:
    """Per-column placeholder, wrapping DATE/TIMESTAMP in conversion functions.

    mapepire-python sends parameters as JSON primitives (strings for dates).
    Db2 for i won't auto-convert VARCHAR → DATE inside a prepared statement,
    so wrap with DATE(?) / TIMESTAMP(?) so the server casts explicitly.
    """
    # SQL0418: a bare ? inside DATE(...) / TIMESTAMP(...) has no inferable type.
    # CAST tells Db2 to treat the marker as a string being converted, which is the
    # form mapepire's JSON-encoded date/timestamp strings arrive as.
    bt = col.base_type
    if bt == "DATE":
        return "CAST(? AS DATE)"
    if bt == "TIMESTAMP":
        return "CAST(? AS TIMESTAMP)"
    return "?"


def _batched_insert_sql(lib: str, table: str, batch_rows: int) -> str:
    cols_list = TABLES[table]
    cols = ", ".join(c.name for c in cols_list)
    row_placeholders = "(" + ", ".join(_placeholder(c) for c in cols_list) + ")"
    values = ", ".join(row_placeholders for _ in range(batch_rows))
    return f"INSERT INTO {lib}.{table} ({cols}) VALUES {values}"


def _grant_sql(lib: str, table: str, user: str) -> str:
    """GRTOBJAUT uses the system name (max 10 chars), not the long SQL name."""
    sysname = SYSTEM_NAMES[table]
    return f"CALL QSYS2.QCMDEXC('GRTOBJAUT OBJ({lib}/{sysname}) OBJTYPE(*FILE) USER({user}) AUT(*USE)')"


def _drop_sql(lib: str, table: str) -> str:
    # IGNORE the SQL0204 (table not found) errors by wrapping in QCMDEXC + DLTF — but
    # plain DROP TABLE IF EXISTS is supported on Db2 for i 7.4+. Use it directly.
    return f"DROP TABLE IF EXISTS {lib}.{table}"


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------
def _chunks(seq: list, size: int) -> Iterable[list]:
    for i in range(0, len(seq), size):
        yield seq[i : i + size]


def load_data(
    seed: int,
    drop: bool,
    grants_only: bool,
    lib: str,
    eng_user: str,
    mcp_user: str,
    creds: DaemonServer,
) -> int:
    failures: list[str] = []
    # date format=iso so CAST(? AS DATE) accepts YYYY-MM-DD strings unambiguously
    # (Db2 for i otherwise depends on the job's session date-format setting).
    options = {"naming": "system", "libraries": lib, "date format": "iso", "time format": "iso"}

    with SQLJob(creds, options=options) as job:
        if grants_only:
            print("Granting per-table *USE to runtime profiles...")
            for table in TABLES:
                for user in (eng_user, mcp_user):
                    _run(job, _grant_sql(lib, table, user), f"GRTOBJAUT {table} → {user}", failures)
            return 0 if not failures else 1

        if drop:
            print("Dropping existing tables (in dependency order)...")
            for table in DROP_ORDER:
                _run(job, _drop_sql(lib, table), f"DROP {table}", failures)

        print(f"\nGenerating data (seed={seed})...")
        tables = generate(seed=seed)
        print(f"  generated: " + ", ".join(f"{name}={len(df):,}" for name, df in tables.items()))
        print()

        for df_name, table in DF_TO_TABLE.items():
            df = tables[df_name]
            print(f"  [{table}] {len(df):,} rows")
            _run(job, _ddl(lib, table), f"CREATE {table}", failures)
            for user in (eng_user, mcp_user):
                _run(job, _grant_sql(lib, table, user), f"GRTOBJAUT {table} → {user}", failures)
            _bulk_insert(job, lib, table, df, failures)

    print()
    if failures:
        print(f"{len(failures)} step(s) failed:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("Load complete.")
    return 0


def _run(job: SQLJob, sql: str, label: str, failures: list[str]) -> None:
    """Execute a single SQL/CL statement, recording failures without raising."""
    try:
        result = job.query_and_run(sql)
    except Exception as exc:  # noqa: BLE001
        failures.append(f"{label}: {exc}")
        print(f"     FAIL  {label}: {str(exc)[:200]}")
        return
    if isinstance(result, dict) and not result.get("success", True):
        failures.append(f"{label}: {result.get('error', result)}")
        print(f"     FAIL  {label}: {str(result.get('error'))[:200]}")
        return
    print(f"     OK    {label}")


def _bulk_insert(job: SQLJob, lib: str, table: str, df: pd.DataFrame, failures: list[str]) -> None:
    cols = DF_COLUMNS[table]
    rows = df[cols].to_dict(orient="records")
    inserted = 0
    for batch in _chunks(rows, BATCH_SIZE):
        params: list[Any] = []
        for row in batch:
            for col in cols:
                params.append(_serialize(row[col]))
        sql = _batched_insert_sql(lib, table, len(batch))
        try:
            # opts is a plain dict per SQLJob.query_and_run signature; QueryOptions schema
            # accepts `parameters: list[Any]` for parameterized statements.
            result = job.query_and_run(sql, opts={"parameters": params})
        except Exception as exc:  # noqa: BLE001
            failures.append(f"INSERT {table} (batch starting row {inserted}): {exc}")
            print(f"     FAIL  INSERT {table} batch@{inserted}: {str(exc)[:200]}")
            return
        if isinstance(result, dict) and not result.get("success", True):
            failures.append(f"INSERT {table} batch@{inserted}: {result.get('error', result)}")
            print(f"     FAIL  INSERT {table} batch@{inserted}: {str(result.get('error'))[:200]}")
            return
        inserted += len(batch)
    print(f"     OK    INSERTED {inserted:,} rows into {lib}.{table}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seed", type=int, default=42, help="Generator seed (default 42)")
    parser.add_argument("--drop", action="store_true", help="DROP TABLE IF EXISTS each table before CREATE")
    parser.add_argument("--grants-only", action="store_true", help="Skip generation/load; only re-issue per-table GRTOBJAUT")
    args = parser.parse_args()

    def req(key: str) -> str:
        val = os.environ.get(key)
        if not val:
            sys.exit(f"error: required env var {key} is not set")
        return val

    host = req("DB2I_HOST")
    port = int(os.environ.get("DB2I_PORT", "8076"))
    admin_user = req("DB2I_ADMIN_USER")
    admin_pass = req("DB2I_ADMIN_PASS")
    lib = os.environ.get("DASH_IBMI_SOURCE_LIB", "DASHDATA")
    eng_user = os.environ.get("DASH_IBMI_ENG_USER", "DASHENG")
    mcp_user = os.environ.get("DASH_IBMI_MCP_USER", "DASHMCP")

    creds = DaemonServer(
        host=host,
        port=port,
        user=admin_user,
        password=admin_pass,
        ignoreUnauthorized=True,
    )
    print(f"Target: {host}:{port} as {admin_user} → library {lib}")

    return load_data(
        seed=args.seed,
        drop=args.drop,
        grants_only=args.grants_only,
        lib=lib,
        eng_user=eng_user,
        mcp_user=mcp_user,
        creds=creds,
    )


if __name__ == "__main__":
    sys.exit(main())
