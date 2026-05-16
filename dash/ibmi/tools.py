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

from dash.ibmi._toolsets import get_toolset, get_toolsets
from dash.ibmi.materialize import materialize_dash_artifact
from dash.tools.save_query import create_save_validated_query_tool
from dash.tools.update_knowledge import create_update_knowledge_tool

DEFAULT_MCP_URL = "http://ibmi-mcp-server:3010/mcp"

# Default tools the MCP server registers when IBMI_ENABLE_DEFAULT_TOOLS=true.
# These aren't declared in any YAML, so they don't appear in toolsets.json —
# pass them through ``include_tools=`` to make them available to an agent.
DEFAULT_MCP_TOOLS = [
    "execute_sql",
    "describe_sql_object",
    "list_schemas",
    "list_tables_in_schema",
    "get_table_columns",
    "get_related_objects",
    "validate_query",
]


def ibmi_tools(
    toolset: str | list[str] | None = None,
    *,
    include_tools: list[str] | None = None,
    requires_confirmation_tools: list[str] | None = None,
    timeout_seconds: int = 60,
) -> MCPTools:
    """Connect to the IBM i MCP server with a curated tool surface.

    Mirrors the pattern in ``ixora-template/agents/utils/toolsets.py:50``:

    - ``toolset`` (positional) — a toolset name from ``tools/toolsets.json``,
      or a list of them. Toolset definitions live in the ``toolsets:`` block
      of each ``tools/*.yaml`` file and get compiled to ``tools/toolsets.json``
      by ``python parse_mcp_tools.py``.
    - ``include_tools`` — extra tool names to add alongside the toolset
      (typically MCP-server built-ins like ``execute_sql`` that aren't
      declared in any YAML).
    - ``requires_confirmation_tools`` — names that should pause for user
      confirmation before execution (see ``build_engineer_tools``).

    Examples::

        ibmi_tools("dash_metrics")
        ibmi_tools(["dash_metrics", "dashwork_discovery"],
                   include_tools=DEFAULT_MCP_TOOLS,
                   requires_confirmation_tools=["execute_sql"])

    When neither ``toolset`` nor ``include_tools`` is set, the agent gets
    every tool the MCP server exposes — useful for exploratory work, not
    recommended for production agents.

    Returns an ``MCPTools`` toolkit bound to ``MCP_URL`` (default points at
    the in-compose ``ibmi-mcp-server`` service). Agno's AgentOS manages the
    toolkit lifecycle alongside the agent.
    """
    tool_names: list[str] = []
    if toolset is not None:
        if isinstance(toolset, str):
            tool_names.extend(get_toolset(toolset))
        else:
            tool_names.extend(get_toolsets(*toolset))
    if include_tools:
        tool_names.extend(include_tools)

    kwargs: dict = {
        "url": getenv("MCP_URL", DEFAULT_MCP_URL),
        "transport": "streamable-http",
        "timeout_seconds": timeout_seconds,
        "requires_confirmation_tools": requires_confirmation_tools or [],
    }
    if tool_names:
        # Deduplicate while preserving order (toolsets may overlap with
        # include_tools, and Agno warns on duplicates).
        seen: set[str] = set()
        deduped: list[str] = []
        for t in tool_names:
            if t not in seen:
                seen.add(t)
                deduped.append(t)
        kwargs["include_tools"] = deduped
    return MCPTools(**kwargs)


def build_analyst_tools(knowledge: Knowledge) -> list:
    """Tools for the Analyst — IBM i reads + knowledge save + reasoning.

    The Analyst gets the full curated metric tools (``dash_metrics``) plus
    the DASHWORK discovery tools (``dashwork_discovery``) plus the MCP
    server's built-in schema/SQL tools.

    ``execute_sql`` is confirmation-gated even though the Analyst's path
    rides DASHMCP (JDBC ``access=read only`` + ``*USE``-only OS authority).
    The Analyst's curated tools and ``describe_sql_object`` /
    ``list_tables_in_schema`` etc. cover the safe everyday surface; raw
    ``execute_sql`` is the one tool that lets the agent compose arbitrary
    SQL, so the user sees it before it runs.
    """
    return [
        ibmi_tools(
            ["dash_metrics", "dashwork_discovery"],
            include_tools=DEFAULT_MCP_TOOLS,
            requires_confirmation_tools=["execute_sql"],
        ),
        create_save_validated_query_tool(knowledge),
        ReasoningTools(),
    ]


def build_engineer_tools(knowledge: Knowledge) -> list:
    """Tools for the Engineer — IBM i reads + DASHWORK writes + knowledge.

    Two confirmation gates protect against accidental damage:

    1. ``execute_sql`` (MCP) requires confirmation — same reasoning as the
       Analyst above, plus the Engineer is more likely to compose
       cross-library probes during a materialization plan.

    2. ``materialize_dash_artifact`` carries its own ``requires_confirmation``
       on its ``@tool`` decorator (see ``dash/ibmi/materialize.py``). Every
       write into DASHWORK gets an explicit user-yes before mapepire receives
       the statement.
    """
    return [
        ibmi_tools(
            ["dash_metrics", "dashwork_discovery"],
            include_tools=DEFAULT_MCP_TOOLS,
            requires_confirmation_tools=["execute_sql"],
        ),
        materialize_dash_artifact,
        create_update_knowledge_tool(knowledge),
        ReasoningTools(),
    ]
