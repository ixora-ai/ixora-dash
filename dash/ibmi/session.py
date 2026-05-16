"""
IBM i Session
=============

Mapepire connection helpers and the Engineer's write guard.

Mirrors the dual-engine pattern from ``db/session.py`` (postgres), but for
Db2 for i over the Mapepire wire protocol:

- ``engineer_pool()`` — a write-capable connection pool used exclusively by
  the ``materialize_dash_artifact`` tool. JDBC libraries list resolves
  unqualified references to DASHWORK first, then DASHDATA.
- ``assert_dash_write()`` — defense-in-depth guard that inspects SQL before
  it reaches mapepire. Rejects reads, rejects writes to DASHDATA, and
  requires DASHWORK to be explicitly qualified on the target.

Reads do not go through this module — they flow through ``ibmi-mcp-server``
with a JDBC ``access=read only`` connection bound to a separate IBM i user
profile (``DASHMCP``) that has only ``*USE`` authority on DASHDATA/DASHWORK.
"""

import os
import re
from functools import lru_cache

from mapepire_python import DaemonServer
from mapepire_python.pool import Pool
from mapepire_python.pool.pool_client import PoolOptions

# ---------------------------------------------------------------------------
# Library configuration (read at import time, like SQLAlchemy URL config)
# ---------------------------------------------------------------------------
SOURCE_LIB = os.environ.get("DASH_IBMI_SOURCE_LIB", "DASHDATA")
DASH_LIB = os.environ.get("DASH_IBMI_DASH_LIB", "DASHWORK")


# ---------------------------------------------------------------------------
# Connection credentials (Engineer profile)
# ---------------------------------------------------------------------------
def _require_env(key: str) -> str:
    """Read an env var or fail with a clear message.

    Called lazily from ``engineer_pool`` so import-time evaluation in
    environments without IBM i credentials (e.g. tests, ``ruff check``)
    keeps working.
    """
    val = os.environ.get(key)
    if not val:
        raise RuntimeError(f"required env var {key} is not set for the DASHENG mapepire pool")
    return val


def _engineer_creds() -> DaemonServer:
    """Build mapepire credentials for the Engineer profile (DASHENG)."""
    return DaemonServer(
        host=_require_env("DB2I_HOST"),
        port=int(os.environ.get("DB2I_PORT", "8076")),
        user=os.environ.get("DASH_IBMI_ENG_USER", "DASHENG"),
        password=_require_env("DASH_IBMI_ENG_PASS"),
        ignoreUnauthorized=True,
    )


def _engineer_options() -> dict:
    """JDBC options for the Engineer connection.

    ``naming=system`` keeps Db2 for i in CL-style library list mode.
    ``libraries`` puts DASHWORK ahead of DASHDATA so unqualified references
    resolve to engineer-owned artifacts first.
    """
    return {"naming": "system", "libraries": f"{DASH_LIB},{SOURCE_LIB}"}


@lru_cache
def engineer_pool() -> Pool:
    """Mapepire connection pool for the Engineer (cached).

    Writes only to DASHWORK. The pool is small (max 4) — the Engineer
    materializes artifacts serially, one statement at a time.
    """
    return Pool(
        PoolOptions(
            creds=_engineer_creds(),
            max_size=4,
            starting_size=1,
            opts=_engineer_options(),  # type: ignore[arg-type]
        )
    )


# ---------------------------------------------------------------------------
# Write guard
# ---------------------------------------------------------------------------
# Anchored to the start of the statement; optionally allows a leading CTE
# (``WITH ... )``) before the write verb so patterns like
# ``WITH src AS (...) INSERT INTO DASHWORK.X ...`` are accepted.
_WRITE_VERB_RE = re.compile(
    r"^\s*(WITH\b[^;]*?\)\s*)?"
    r"(CREATE|DROP|ALTER|INSERT|UPDATE|DELETE|MERGE|RENAME|GRANT|REVOKE|LABEL|COMMENT|TRUNCATE)\b",
    re.IGNORECASE,
)

# Matches DDL/DML whose **target** is DASHDATA. Mirrors the postgres
# ``_PUBLIC_WRITE_RE`` shape: a write verb, the object kind it acts on,
# then a ``SOURCE_LIB.`` prefix. We can't just look for ``DASHDATA.``
# anywhere in the statement — that would block legitimate writes like
# ``CREATE VIEW DASHWORK.X AS SELECT * FROM DASHDATA.CUSTOMERS``.
_DASHDATA_WRITE_RE = re.compile(
    rf"""(?ix)
    # DDL targeting DASHDATA
    (?:create|alter|drop)\s+
    (?:or\s+replace\s+)?
    (?:(?:temp|temporary|unlogged|materialized|global|local)\s+)?
    (?:table|view|index|sequence|function|procedure|trigger|type|alias|synonym|variable|mask|permission)\s+
    (?:if\s+(?:not\s+)?exists\s+)?
    {SOURCE_LIB}\s*\.
    |
    # DML targeting DASHDATA
    insert\s+into\s+{SOURCE_LIB}\s*\.
    |
    update\s+{SOURCE_LIB}\s*\.
    |
    delete\s+from\s+{SOURCE_LIB}\s*\.
    |
    merge\s+into\s+{SOURCE_LIB}\s*\.
    |
    truncate\s+(?:table\s+)?{SOURCE_LIB}\s*\.
    |
    rename\s+(?:table\s+)?{SOURCE_LIB}\s*\.
    |
    # Catalog ops targeting a DASHDATA object
    (?:label|comment)\s+on\s+\w+\s+{SOURCE_LIB}\s*\.
    |
    (?:grant|revoke)\b[^;]*\bon\s+(?:\w+\s+)?{SOURCE_LIB}\s*\.
    """,
)

# Requires the DASHWORK library to appear qualified somewhere in the
# statement (e.g. ``DASHWORK.MONTHLY_MRR``). Without this anchor, the
# Engineer would be free to mutate the current library — which mapepire's
# ``libraries`` list could resolve to DASHWORK or DASHDATA.
_DASHWORK_QUALIFIED_RE = re.compile(rf"\b{DASH_LIB}\s*\.", re.IGNORECASE)


def assert_dash_write(sql: str) -> None:
    """Raise ``ValueError`` unless ``sql`` is a write targeting DASHWORK only.

    Three rules, applied in order:

    1. The statement must begin with a write verb. A leading
       ``WITH ... )`` CTE is allowed before the verb.
    2. No write verb may be followed by ``{SOURCE_LIB}.`` anywhere in the
       statement — DASHDATA is strictly read-only.
    3. ``{DASH_LIB}.`` must appear in the statement — every materialized
       artifact must be explicitly qualified.

    Args:
        sql: The SQL statement to validate.

    Raises:
        ValueError: If any of the three rules above is violated.
    """
    if not _WRITE_VERB_RE.search(sql):
        raise ValueError(
            "materialize_dash_artifact only accepts write statements "
            "(CREATE/DROP/ALTER/INSERT/UPDATE/DELETE/MERGE/...). "
            "Use the MCP run-sql-query tool for reads."
        )
    if _DASHDATA_WRITE_RE.search(sql):
        raise ValueError(f"writes against {SOURCE_LIB} are not permitted")
    if not _DASHWORK_QUALIFIED_RE.search(sql):
        raise ValueError(f"target object must be qualified with {DASH_LIB}.")
