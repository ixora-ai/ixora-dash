"""
Toolset name → tool-list resolution for ``ibmi_tools()``.

Single source of truth: ``tools/*.yaml`` files declare both tools and toolsets.
Run ``python parse_mcp_tools.py`` to regenerate ``tools/toolsets.json`` after
editing any YAML file (the MCP server's own ``YAML_AUTO_RELOAD=true`` handles
its side; this file is what the Python agent code reads to translate
``ibmi_tools("dash_metrics")`` into the actual list of tool names).

Usage:
    from dash.ibmi._toolsets import get_toolset, get_toolsets

    MCPTools(include_tools=get_toolset("dash_metrics"))
    MCPTools(include_tools=get_toolsets("dash_metrics", "dashwork_discovery"))

Mirrors the pattern from ixora-template's ``agents/utils/tools.py``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, NotRequired, TypedDict


class _ToolsetEntry(TypedDict):
    tools: list[str]
    source: str
    title: NotRequired[str]
    description: NotRequired[str]
    tool_metadata: NotRequired[dict[str, dict[str, Any]]]


_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_TOOLSETS_FILE = _PROJECT_ROOT / "tools" / "toolsets.json"


def _load() -> dict[str, _ToolsetEntry]:
    try:
        return json.loads(_TOOLSETS_FILE.read_text())
    except FileNotFoundError as exc:
        raise RuntimeError(
            f"Toolsets manifest not found at {_TOOLSETS_FILE}. "
            "Run `python parse_mcp_tools.py` to regenerate it from the YAML "
            "files in tools/."
        ) from exc


_TOOLSETS: dict[str, _ToolsetEntry] = _load()


def get_toolset(name: str) -> list[str]:
    """Return the tool name list for ``name``. ``KeyError`` if unknown."""
    return list(_TOOLSETS[name]["tools"])


def get_toolsets(*names: str) -> list[str]:
    """Concatenate multiple toolsets into a deduplicated, order-preserving list."""
    seen: set[str] = set()
    result: list[str] = []
    for name in names:
        for tool in get_toolset(name):
            if tool not in seen:
                seen.add(tool)
                result.append(tool)
    return result


def list_toolsets() -> list[str]:
    """Every toolset name currently declared in ``tools/toolsets.json``."""
    return list(_TOOLSETS.keys())
