"""Decides which tool calls need the user's approval.

Contract
--------
- ``ApprovalMode``: ``"ask"``, ``"edits"`` (changing files in the workspace is free) or
  ``"auto"`` (everything is free, for use inside a container).
- ``APPROVAL_MODE_KEY`` and ``read_approval_mode(config)``: where a run's config holds the mode.
  ``ConfigurationError`` when it is missing.
- ``approval_reason(call, *, mode, workspace, allowed_commands) -> str | None``: why the call
  needs approval, as the end of a sentence about it; ``None``: it may run.
  - A command always does, unless this exact command was allowed. Not its beginning: allowing
    ``git status`` must not allow ``git status; rm -r .``.
  - A path outside the workspace, or a ``.env`` file, always does, in both asking modes.
  - So does changing anything in a ``.git`` folder: git runs commands that its files name.
  - Arguments of the wrong form do not: the tool answers them with an error and does nothing.
  - A tool without a rule does, so that a new tool cannot slip through.
- ``ApprovalRequest``: what the user is shown about one call.
- ``approval_requests(calls, *, decided, tool_names, ...)``: the requests for the calls that
  need approval and have no decision. A tool that does not exist is left out, since it cannot run.

It reads the file system to follow links, and changes nothing.

This module does NOT ask the user (``approval_node.py``) or run tools (``tool_node.py``).
"""

import re
from collections.abc import Collection, Sequence
from typing import Final, Literal, TypedDict, cast

from langchain_core.runnables import RunnableConfig

from base_harness.errors import ConfigurationError
from base_harness.types import ToolCall
from coding_harness.workspace import ResolvedPath, Workspace

type ApprovalMode = Literal["ask", "edits", "auto"]

APPROVAL_MODE_KEY: Final = "approval_mode"

# They read the workspace's own files or public pages; search_files refuses to leave it.
_FREE_TOOLS: Final = frozenset({"search_files", "web_search", "load_skill", "delegate_to_explorer"})


class ApprovalRequest(TypedDict):
    """One tool call the user must decide about, as plain data that can be stored."""

    tool_call_identifier: str
    tool_name: str
    arguments: dict[str, object] | str
    reason: str


def read_approval_mode(config: RunnableConfig) -> ApprovalMode:
    """Return the approval mode of this run."""
    mode = config.get("configurable", {}).get(APPROVAL_MODE_KEY)

    if mode not in ("ask", "edits", "auto"):
        raise ConfigurationError(f"The run has no valid {APPROVAL_MODE_KEY}: {mode!r}.")

    return cast(ApprovalMode, mode)


# ---- One call ----


def approval_reason(
    call: ToolCall,
    *,
    mode: ApprovalMode,
    workspace: Workspace,
    allowed_commands: Collection[str],
) -> str | None:
    """Return why ``call`` needs approval, or ``None``."""
    if mode == "auto" or call.tool_name in _FREE_TOOLS or isinstance(call.arguments, str):
        return None

    match call.tool_name:
        case "bash":
            command = call.arguments.get("command")
            needs_approval = isinstance(command, str) and command not in allowed_commands

            return "runs a command" if needs_approval else None

        case "read_file" | "edit_file" | "write_file":
            path = call.arguments.get("path")

            if not isinstance(path, str):
                return None

            return _file_reason(
                workspace.resolve(path), changes_file=call.tool_name != "read_file", mode=mode
            )

        case _:
            return "has no approval rule"


def _file_reason(file: ResolvedPath, *, changes_file: bool, mode: ApprovalMode) -> str | None:
    """Return why a call about ``file`` needs approval, or ``None``."""
    if not file.is_inside:
        return f"is about a file outside the workspace, {file.path}"

    if file.is_secret:
        return "is about a file that may hold secrets"

    if changes_file and ".git" in re.split(r"[/\\]", file.path.lower()):
        return "changes git's own files, which can make git run commands"

    return "changes a file" if changes_file and mode == "ask" else None


# ---- All the calls of a reply ----


def approval_requests(
    calls: Sequence[ToolCall],
    *,
    decided: Collection[str],
    tool_names: Collection[str],
    mode: ApprovalMode,
    workspace: Workspace,
    allowed_commands: Collection[str],
) -> list[ApprovalRequest]:
    """Return a request for each call that needs approval and has no decision."""
    requests: list[ApprovalRequest] = []

    for call in calls:
        if call.tool_call_identifier in decided or call.tool_name not in tool_names:
            continue

        reason = approval_reason(
            call, mode=mode, workspace=workspace, allowed_commands=allowed_commands
        )

        if reason is not None:
            arguments = call.arguments

            requests.append(
                ApprovalRequest(
                    tool_call_identifier=call.tool_call_identifier,
                    tool_name=call.tool_name,
                    arguments=arguments if isinstance(arguments, str) else dict(arguments),
                    reason=reason,
                )
            )

    return requests
