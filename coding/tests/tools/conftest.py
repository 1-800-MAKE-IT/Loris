"""Shared by the tool tests: a real workspace, and the tools called as the graph calls them.

Contract
--------
Fixtures:
- ``workspace``: a ``LocalWorkspace`` over an empty temporary folder.
- ``call_tool``: ``await call_tool(name, **arguments) -> ToolOutcome``, through ``BoundTool``, so
  argument validation and recoverable errors are part of every test.

Nothing is faked: the tools run real programs and touch real files. The web search tool has a
test of its own, with a fake network.
"""

from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from base_harness.tools import ToolOutcome
from coding_harness.tools import coding_tools
from coding_harness.workspace import LocalWorkspace

type ToolCaller = Callable[..., Awaitable[ToolOutcome]]


@pytest.fixture
def workspace(tmp_path: Path) -> LocalWorkspace:
    return LocalWorkspace(tmp_path, hidden_variables=())


@pytest.fixture
def call_tool(workspace: LocalWorkspace) -> ToolCaller:
    tools = {str(tool.name): tool for tool in coding_tools(workspace, web_search_key=None)}

    async def call(name: str, **arguments: object) -> ToolOutcome:
        return await tools[name].invoke(arguments, {})

    return call
