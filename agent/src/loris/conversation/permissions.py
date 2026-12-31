"""Decides which tool calls may run, which need the user's approval, and which never run.

Contract
--------
- ``refusal_reason(call, *, mode, workspace) -> str | None``: what the model is told about a call
  that must not run, whoever approves it; ``None``: it may be considered.
  - In ``plan`` nothing changes but the agent's own notes: no command and no other file. A worker
    may start: it is held to the same rule, and one that waited when the mode changed can report.
  - On the user's own machine the safety floor of ``protected_places.py`` holds in every mode. A
    workspace that ``is_disposable``, a container, has none.
- ``approval_reason(call, *, permissions, workspace) -> str | None``: why the call needs approval,
  as the end of a sentence about it; ``None``: it may run.
  - A command always does, unless this exact command was allowed. Not its beginning: allowing
    ``git status`` must not allow ``git status; rm -r .``.
  - A path outside the workspace, or a ``.env`` file, always does, in every mode that asks.
  - The agent's notes (``workspace/notes_folder.py``) may be written freely, in every mode.
  - Changing anything in a ``.git`` folder needs it: git runs commands that its files name.
  - Arguments of the wrong form do not: the tool answers them with an error and does nothing.
  - A tool without a rule does, so that a new tool cannot slip through.
- ``ApprovalRequest``: what the user is shown about one call, and which agent asks. Its
  ``question_identifier`` is unique for this question, unlike the call's identifier: a server may
  use that again.
- ``approval_requests(calls, *, decided, tool_names, ...)``: the requests for the calls that need
  approval and have no decision. Left out: a tool that does not exist, and a refused call.

It reads the file system to follow links, and changes nothing.

This module does NOT ask the user (``approval_node.py``) or run tools (``tool_node.py``).
"""

import re
from collections.abc import Collection, Sequence
from typing import Final, TypedDict

from base_harness.types import ToolCall
from loris.conversation.protected_places import change_refusal, command_refusal
from loris.conversation.run_permissions import ApprovalMode, RunPermissions
from loris.workspace import ResolvedPath, Workspace, is_note

# They read the workspace's own files or public pages, or start a subagent under the same rules.
_FREE_TOOLS: Final = frozenset(
    {"search_files", "web_search", "load_skill", "delegate_to_explorer", "delegate_to_worker"}
)
_CHANGING_TOOLS: Final = frozenset({"bash", "edit_file", "write_file"})

_ONLY_PLANNING: Final = (
    "Not run: this chat is in plan mode, which only reads; you may write only your own notes. "
    "Finish the plan and describe the changes. The user changes the mode when they want them made."
)


class ApprovalRequest(TypedDict):
    """One tool call the user must decide about, as plain data that can be stored."""

    question_identifier: str
    tool_call_identifier: str
    agent_name: str
    tool_name: str
    arguments: dict[str, object] | str
    reason: str


# ---- One call ----


def refusal_reason(call: ToolCall, *, mode: ApprovalMode, workspace: Workspace) -> str | None:
    """Return why ``call`` must not run at all, or ``None``."""
    arguments = {} if isinstance(call.arguments, str) else call.arguments
    command, path = arguments.get("command"), arguments.get("path")

    if mode == "plan" and call.tool_name in _CHANGING_TOOLS:
        writes_note = isinstance(path, str) and is_note(workspace.resolve(path), workspace)

        return None if writes_note else _ONLY_PLANNING

    if workspace.is_disposable:
        return None

    if call.tool_name == "bash" and isinstance(command, str):
        return command_refusal(command, workspace=workspace)

    if call.tool_name in ("edit_file", "write_file") and isinstance(path, str):
        return change_refusal(workspace.resolve(path).path, workspace=workspace)

    return None


def approval_reason(
    call: ToolCall, *, permissions: RunPermissions, workspace: Workspace
) -> str | None:
    """Return why ``call`` needs approval, or ``None``."""
    mode = permissions.mode

    if mode == "auto" or call.tool_name in _FREE_TOOLS or isinstance(call.arguments, str):
        return None

    match call.tool_name:
        case "bash":
            command = call.arguments.get("command")
            needs_approval = (
                isinstance(command, str) and command not in permissions.allowed_commands
            )

            return "runs a command" if needs_approval else None

        case "read_file" | "edit_file" | "write_file":
            path = call.arguments.get("path")

            if not isinstance(path, str):
                return None

            file = workspace.resolve(path)
            asks_about_changes = mode in ("plan", "ask") and not is_note(file, workspace)

            return _file_reason(
                file,
                changes_file=call.tool_name != "read_file",
                asks_about_changes=asks_about_changes,
            )

        case _:
            return "has no approval rule"


def _file_reason(file: ResolvedPath, *, changes_file: bool, asks_about_changes: bool) -> str | None:
    """Return why a call about ``file`` needs approval, or ``None``."""
    if not file.is_inside:
        return f"is about a file outside the workspace, {file.path}"

    if file.is_secret:
        return "is about a file that may hold secrets"

    if changes_file and ".git" in re.split(r"[/\\]", file.path.lower()):
        return "changes git's own files, which can make git run commands"

    return "changes a file" if changes_file and asks_about_changes else None


# ---- All the calls of a reply ----


def question_identifier(asking_step: str, call: ToolCall) -> str:
    """Return the name of the question that one step of a graph asks about ``call``."""
    return f"{asking_step}/{call.tool_call_identifier}"


def approval_requests(
    calls: Sequence[ToolCall],
    *,
    decided: Collection[str],
    tool_names: Collection[str],
    permissions: RunPermissions,
    workspace: Workspace,
    agent_name: str,
    asking_step: str,
) -> list[ApprovalRequest]:
    """Return a request for each call that needs approval and has no decision."""
    requests: list[ApprovalRequest] = []

    for call in calls:
        if call.tool_call_identifier in decided or call.tool_name not in tool_names:
            continue

        if refusal_reason(call, mode=permissions.mode, workspace=workspace) is not None:
            continue

        reason = approval_reason(call, permissions=permissions, workspace=workspace)

        if reason is not None:
            arguments = call.arguments

            requests.append(
                ApprovalRequest(
                    question_identifier=question_identifier(asking_step, call),
                    tool_call_identifier=call.tool_call_identifier,
                    agent_name=agent_name,
                    tool_name=call.tool_name,
                    arguments=arguments if isinstance(arguments, str) else dict(arguments),
                    reason=reason,
                )
            )

    return requests
