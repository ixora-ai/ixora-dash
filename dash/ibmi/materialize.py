"""Engineer write tool — the only path that writes to DASHWORK.

``materialize_dash_artifact`` is the Engineer's sole mutation surface:
every CREATE/DROP/ALTER/INSERT/UPDATE/DELETE the agent issues against
IBM i must funnel through this tool. Reads stay on the MCP read path
(``run-sql-query``) bound to the read-only DASHMCP profile.
"""

import re

from agno.tools import tool
from agno.utils.log import logger
from mapepire_python import Error as MapepireError
from mapepire_python.client.sql_job import SQLJob

from dash.ibmi.session import DASH_LIB, assert_dash_write, engineer_creds, engineer_options

# Pull the leading verb out of the statement (after an optional CTE prefix)
# so we can put it in the success message. Same shape as the verb portion of
# ``_WRITE_VERB_RE`` in ``session.py``.
_LEADING_VERB_RE = re.compile(
    r"^\s*(?:WITH\b[^;]*?\)\s*)?"
    r"(CREATE|DROP|ALTER|INSERT|UPDATE|DELETE|MERGE|RENAME|GRANT|REVOKE|LABEL|COMMENT|TRUNCATE)\b",
    re.IGNORECASE,
)

# First reference to ``DASHWORK.<object>`` — used as the "target" in the
# success message so the Engineer's transcript shows what landed.
_DASH_TARGET_RE = re.compile(
    rf"\b{DASH_LIB}\s*\.\s*([A-Za-z_][A-Za-z0-9_]*)",
    re.IGNORECASE,
)


def _summarize(sql: str) -> tuple[str, str]:
    """Return ``(verb, target)`` for the success message."""
    verb_match = _LEADING_VERB_RE.search(sql)
    target_match = _DASH_TARGET_RE.search(sql)
    verb = verb_match.group(1).upper() if verb_match else "WRITE"
    target = f"{DASH_LIB}.{target_match.group(1).upper()}" if target_match else DASH_LIB
    return verb, target


@tool(requires_confirmation=True)
def materialize_dash_artifact(sql: str) -> str:
    """Execute a write statement against the DASHWORK library.

    This tool is for **writes only**. Reads must use the MCP
    ``run-sql-query`` tool against DASHDATA/DASHWORK. The statement is
    validated by ``assert_dash_write`` before execution:

    - must begin with a write verb (CREATE/DROP/ALTER/INSERT/...);
    - must not write to DASHDATA;
    - must qualify the target with ``DASHWORK.``.

    Use this to materialize derived artifacts: views, summary tables,
    indexes. Call ``update_knowledge`` after a successful materialization
    so the Analyst can discover the new artifact.

    Args:
        sql: A single Db2 for i write statement. No trailing semicolon
             required.

    Returns:
        A one-line status string:

        - ``"OK: <VERB> <TARGET>"`` on success;
        - ``"REJECTED: <reason>"`` if the guard refuses the statement;
        - ``"FAILED: <sqlstate> — <message>"`` if mapepire/Db2 errors.
    """
    try:
        assert_dash_write(sql)
    except ValueError as exc:
        return f"REJECTED: {exc}"

    verb, target = _summarize(sql)

    try:
        with SQLJob(engineer_creds(), options=engineer_options()) as job:
            result = job.query_and_run(sql)
    except MapepireError as exc:
        sql_state = getattr(exc, "sqlstate", None) or "unknown"
        logger.error(f"materialize_dash_artifact failed [{sql_state}]: {exc}")
        return f"FAILED: {sql_state} — {exc}"
    except (RuntimeError, OSError) as exc:
        logger.error(f"materialize_dash_artifact transport error: {exc}")
        return f"FAILED: unknown — {exc}"

    if isinstance(result, dict) and not result.get("success", True):
        sql_state = result.get("sql_state") or "unknown"
        err = result.get("error") or str(result)
        logger.error(f"materialize_dash_artifact failed [{sql_state}]: {err}")
        return f"FAILED: {sql_state} — {err}"

    return f"OK: {verb} {target}"
