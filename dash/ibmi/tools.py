"""Per-agent tool assembly for ixora-dash on IBM i.

Replaces ``dash/tools/build.py`` from the postgres source. The boundary
shape is the same — Analyst gets reads, Engineer gets reads + a single
scoped write tool — but the substrate is different:

- Reads for both agents go through the IBM i MCP server (``MCP_URL``)
  using the read-only DASHMCP profile. JDBC ``access=read only`` plus the
  profile's *USE-only authorities mean the MCP layer cannot mutate IBM i
  regardless of what the agent asks for.
- Engineer writes go through ``materialize_dash_artifact``, which talks
  to mapepire directly under the DASHENG profile. The Python-side
  ``assert_dash_write`` guard, the JDBC library list, and IBM i object
  authority all combine to scope writes to DASHWORK only.
"""

from __future__ import annotations

from os import getenv

from agno.knowledge import Knowledge
from agno.tools.mcp import MCPTools
from agno.tools.reasoning import ReasoningTools

from dash.ibmi.materialize import materialize_dash_artifact
from dash.tools.save_query import create_save_validated_query_tool
from dash.tools.update_knowledge import create_update_knowledge_tool

DEFAULT_MCP_URL = "http://ibmi-mcp-server:3010/mcp"


def ibmi_tools(
    *,
    include_tools: list[str] | None = None,
    requires_confirmation_tools: list[str] | None = None,
    timeout_seconds: int = 60,
) -> MCPTools:
    """Connect to the IBM i MCP server.

    Returns an ``MCPTools`` toolkit bound to ``MCP_URL`` (default points at
    the in-compose ``ibmi-mcp-server`` service). Agno's AgentOS manages the
    lifecycle — the toolkit is initialized and disposed alongside the agent
    that owns it.

    The MCP server itself decides which tools are exposed (see
    ``tools/dash.yaml``, ``tools/dashwork.yaml`` and
    ``IBMI_ENABLE_DEFAULT_TOOLS``). Pass ``include_tools`` to narrow the
    surface to a curated subset, and ``requires_confirmation_tools`` to gate
    specific tools behind a user prompt (see ixora-template's
    agents/utils/toolsets.py for the pattern this mirrors).
    """
    return MCPTools(
        url=getenv("MCP_URL", DEFAULT_MCP_URL),
        transport="streamable-http",
        timeout_seconds=timeout_seconds,
        include_tools=include_tools,
        requires_confirmation_tools=requires_confirmation_tools or [],
    )


def build_analyst_tools(knowledge: Knowledge) -> list:
    """Tools for the Analyst — IBM i reads + knowledge save + reasoning.

    The Analyst sees both DASHDATA (source) and DASHWORK (Engineer-
    materialized) via the MCP toolset. Writes are impossible at the OS
    + driver level (DASHMCP profile + JDBC ``access=read only``), so no
    confirmation is required on Analyst's read path — it would only add
    friction without changing safety.
    """
    return [
        ibmi_tools(),
        create_save_validated_query_tool(knowledge),
        ReasoningTools(),
    ]


def build_engineer_tools(knowledge: Knowledge) -> list:
    """Tools for the Engineer — IBM i reads + DASHWORK writes + knowledge.

    Two confirmation gates protect against accidental damage:

    1. ``execute_sql`` (MCP) requires confirmation. The Engineer's MCP path
       still rides DASHMCP (read-only at the JDBC layer), but ad-hoc SQL
       from the Engineer's reasoning chain is the riskiest read surface in
       the stack — large scans, cross-library probes, anything that touches
       DASHDATA. The user sees the SQL before it runs.

    2. ``materialize_dash_artifact`` carries its own ``requires_confirmation``
       on its ``@tool`` decorator (see ``dash/ibmi/materialize.py``). Every
       write into DASHWORK gets an explicit user-yes before mapepire receives
       the statement.
    """
    return [
        ibmi_tools(requires_confirmation_tools=["execute_sql"]),
        materialize_dash_artifact,
        create_update_knowledge_tool(knowledge),
        ReasoningTools(),
    ]
