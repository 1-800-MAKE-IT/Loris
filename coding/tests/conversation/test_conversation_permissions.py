"""Every rule about which tool calls need the user's approval.

Contract under test (``permissions.py``):
- the table of the plan's section 4, one case per cell that differs;
- a command is allowed only when it is exactly the one the user allowed;
- wrong arguments and tools that do not exist need no approval, because nothing would run;
- every tool the agent has is covered by a rule, and a tool without one asks.

The workspace is a real folder, so paths are judged as they are in use.
"""

from pathlib import Path

import pytest

from base_harness.types import ToolCall, ToolCallIdentifier, ToolName
from coding_harness.conversation.permissions import (
    ApprovalMode,
    approval_reason,
    approval_requests,
)
from coding_harness.tools import coding_tools
from coding_harness.workspace import LocalWorkspace

FREE = None
RUNS, CHANGES, OUTSIDE, SECRET = "runs a command", "changes a file", "outside", "secrets"
GIT = "git's own files"


def call(tool_name: str, arguments: dict[str, object] | str) -> ToolCall:
    return ToolCall(ToolCallIdentifier("call-1"), ToolName(tool_name), arguments)


@pytest.fixture
def workspace(tmp_path: Path) -> LocalWorkspace:
    return LocalWorkspace(tmp_path, hidden_variables=())


@pytest.mark.parametrize(
    ("tool_name", "arguments", "in_ask", "in_edits"),
    [
        ("bash", {"command": "git push"}, RUNS, RUNS),
        ("bash", {"command": "git status"}, FREE, FREE),
        ("bash", {"command": "git status; git push"}, RUNS, RUNS),
        ("bash", {"command": 5}, FREE, FREE),
        ("bash", '{"command": "git push', FREE, FREE),
        ("read_file", {"path": "main.py"}, FREE, FREE),
        ("read_file", {"path": "../main.py"}, OUTSIDE, OUTSIDE),
        ("read_file", {"path": ".env"}, SECRET, SECRET),
        ("read_file", {"path": ".env.example"}, FREE, FREE),
        ("edit_file", {"path": "main.py"}, CHANGES, FREE),
        ("write_file", {"path": "main.py"}, CHANGES, FREE),
        ("write_file", {"path": "../main.py"}, OUTSIDE, OUTSIDE),
        ("write_file", {"path": "folder/.env"}, SECRET, SECRET),
        ("write_file", {"path": ".GIT/config"}, GIT, GIT),
        ("edit_file", {"path": "folder/.git/hooks/x"}, GIT, GIT),
        ("read_file", {"path": ".git/config"}, FREE, FREE),
        ("write_file", {"path": ".gitignore"}, CHANGES, FREE),
        ("write_file", {}, FREE, FREE),
        ("search_files", {"text_pattern": "x"}, FREE, FREE),
        ("load_skill", {"skill_name": "x"}, FREE, FREE),
        ("a_new_tool", {}, "no approval rule", "no approval rule"),
    ],
)
def test_each_rule(
    workspace: LocalWorkspace,
    tool_name: str,
    arguments: dict[str, object] | str,
    in_ask: str | None,
    in_edits: str | None,
) -> None:
    expected: dict[ApprovalMode, str | None] = {"ask": in_ask, "edits": in_edits, "auto": FREE}

    for mode, reason in expected.items():
        found = approval_reason(
            call(tool_name, arguments),
            mode=mode,
            workspace=workspace,
            allowed_commands=["git status"],
        )
        assert (found is None) if reason is None else (reason in (found or ""))


def test_every_tool_has_a_rule_and_an_unknown_one_is_not_asked_about(
    workspace: LocalWorkspace,
) -> None:
    names = {str(tool.name) for tool in coding_tools(workspace, web_search_key="key")}
    calls = [call(name, {}) for name in (*names, "no_such_tool")]

    requests = approval_requests(
        calls,
        decided=(),
        tool_names=names,
        mode="ask",
        workspace=workspace,
        allowed_commands=(),
    )

    assert requests == []
