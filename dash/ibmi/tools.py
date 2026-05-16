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
    surface to a curated subset.
    """
    return MCPTools(
        url=getenv("MCP_URL", DEFAULT_MCP_URL),
        transport="streamable-http",
        timeout_seconds=timeout_seconds,
        include_tools=include_tools,
    )


def build_analyst_tools(knowledge: Knowledge) -> list:
    """Tools for the Analyst — IBM i reads + knowledge save + reasoning.

    The Analyst sees both DASHDATA (source) and DASHWORK (Engineer-
    materialized) via the MCP toolset. Writes are impossible at the OS
    + driver level; no Python guard required on this path.
    """
    return [
        ibmi_tools(),
        create_save_validated_query_tool(knowledge),
        ReasoningTools(),
    ]


def build_engineer_tools(knowledge: Knowledge) -> list:
    """Tools for the Engineer — IBM i reads + DASHWORK writes + knowledge.

    ``materialize_dash_artifact`` is the *only* write surface. Reads still
    flow through the MCP toolset to keep observability and rate-limiting
    consistent with the Analyst.
    """
    return [
        ibmi_tools(),
        materialize_dash_artifact,
        create_update_knowledge_tool(knowledge),
        ReasoningTools(),
    ]
