"""Puts the coding tools together over one workspace.

Contract
--------
- ``coding_tools(workspace, *, web_search_key: str | None) -> tuple[BoundTool, ...]``: the main
  agent's tools: ``bash``, ``edit_file``, ``read_file``, ``search_files``, ``write_file`` and,
  when there is a Tavily key, ``web_search``.
- ``reading_tool_definitions(workspace) -> tuple[ToolDefinition, ...]``: ``read_file`` and
  ``search_files``, for an agent of the library, which binds its tools from a registry itself.

A tool holds its workspace, not a configuration, so every definition uses ``NoConfiguration``.

This module does NOT define tools (one module each) or run them (the library does).
"""

from typing import Any

from base_harness.tools import BoundTool, NoConfiguration, ToolDefinition
from coding_harness.tools.bash_tool import bash_definition
from coding_harness.tools.edit_file_tool import edit_file_definition
from coding_harness.tools.read_file_tool import read_file_definition
from coding_harness.tools.search_files_tool import search_files_definition
from coding_harness.tools.web_search_tool import web_search_definition
from coding_harness.tools.write_file_tool import write_file_definition
from coding_harness.workspace import Workspace


def coding_tools(workspace: Workspace, *, web_search_key: str | None) -> tuple[BoundTool, ...]:
    """Return the main agent's tools."""
    definitions: list[ToolDefinition[Any, Any]] = [
        bash_definition(workspace),
        edit_file_definition(workspace),
        write_file_definition(workspace),
        *reading_tool_definitions(workspace),
    ]

    if web_search_key is not None:
        definitions.append(web_search_definition(web_search_key))

    return tuple(BoundTool(definition, NoConfiguration()) for definition in definitions)


def reading_tool_definitions(workspace: Workspace) -> tuple[ToolDefinition[Any, Any], ...]:
    """Return the tools that only read the workspace."""
    return (read_file_definition(workspace), search_files_definition(workspace))
