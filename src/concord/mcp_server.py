"""``concord mcp``: a stdio MCP server over Concord's read-only tools (item 17a).

Needs the optional ``mcp`` extra (``uv sync --extra mcp``). The tool logic lives in
:mod:`concord.mcp_tools` so it is testable without the SDK.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from concord import mcp_library, mcp_tools
from concord.mcp_tools import ToolError

INSTRUCTIONS = (
    "Concord answers questions about FIX rules of engagement deterministically: what a tag is, "
    "whether a broker algo spec uses standard tags correctly, what changed between two spec "
    "versions, and what a spec contains. Tools only read the files you name."
)


def _run(fn: Any, *args: Any) -> str:
    try:
        result = fn(*args)
    except ToolError as exc:
        raise ValueError(str(exc)) from exc
    return result["summary"] + "\n" + json.dumps(result["data"], indent=2, ensure_ascii=False)


def build_server(libraries: list[Path] | None = None) -> Any:
    try:
        from mcp.server.mcpserver import MCPServer
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise RuntimeError(
            "the MCP SDK is not installed; expected `uv sync --extra mcp` (or pip install "
            "'concord[mcp]')"
        ) from exc
    server = MCPServer("concord", instructions=INSTRUCTIONS)
    library = mcp_library.SpecLibrary.load(libraries) if libraries else None

    @server.tool()
    def fix_field(tag: int, fix_version: str = "latest") -> str:
        """Look up a FIX tag: name, type, code set values. fix_version: 4.2, 4.4 or latest."""
        return _run(mcp_tools.fix_field, tag, fix_version)

    @server.tool()
    def lint_spec(path: str, fix_version: str = "latest") -> str:
        """Check a spec file's standard FIX tags against the FIX dictionary."""
        return _run(mcp_tools.lint_spec_tool, path, fix_version)

    @server.tool()
    def diff_specs(old_path: str, new_path: str) -> str:
        """Classify the changes between two spec files as breaking, additive or cosmetic."""
        return _run(mcp_tools.diff_specs_tool, old_path, new_path)

    @server.tool()
    def describe_spec(path: str) -> str:
        """List a spec file's strategies, parameters, FIX tags and citations."""
        return _run(mcp_tools.describe_spec, path)

    @server.tool()
    def list_specs() -> str:
        """List the specs in the loaded library (needs `concord mcp --library DIR`)."""
        return _run(mcp_library.list_specs, library)

    @server.tool()
    def find_parameter(query: str, strategy: str | None = None) -> str:
        """Find parameters across the library by name (substring) or FIX tag (digits)."""
        return _run(mcp_library.find_parameter, library, query, strategy)

    @server.tool()
    def compare_strategies(names: list[str]) -> str:
        """Compare same-named strategies across providers: parameters, tags, disagreements."""
        return _run(mcp_library.compare_strategies, library, names)

    @server.tool()
    def get_strategy(provider: str, name: str) -> str:
        """Return one provider's strategy in full, with citations."""
        return _run(mcp_library.get_strategy, library, provider, name)

    return server


def serve(libraries: list[Path] | None = None) -> None:
    build_server(libraries).run("stdio")
