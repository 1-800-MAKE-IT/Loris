"""What the system prompt says about the project, read from its workspace.

Contract
--------
``async project_context(workspace) -> dict[str, str]``: the variables of the prompt that depend on
the folder and the day:
- ``workspace_root``, ``platform`` and ``date``;
- ``git_branch``: empty outside a git folder, or on no branch;
- ``project_instructions``: the text of ``AGENTS.md``, else of ``CLAUDE.md``, else empty. After
  ``MAXIMUM_INSTRUCTION_CHARACTERS`` it is cut, with a line that says so.

It is read once, when a chat begins. The prompt then never changes, which keeps the model's cache.
Everything is read through the workspace, so it also works inside a container.

This module does NOT render the prompt (``coding_harness.py`` does).
"""

from datetime import date
from typing import Final

from base_harness.errors import ToolExecutionError
from coding_harness.workspace import Workspace

MAXIMUM_INSTRUCTION_CHARACTERS: Final = 8_000

_INSTRUCTION_FILES: Final = ("AGENTS.md", "CLAUDE.md")
_TIMEOUT_SECONDS: Final = 20


async def project_context(workspace: Workspace) -> dict[str, str]:
    """Return the prompt's variables about the project."""
    return {
        "workspace_root": workspace.root,
        "platform": workspace.platform,
        "date": date.today().isoformat(),
        "git_branch": await _git_branch(workspace),
        "project_instructions": await _project_instructions(workspace),
    }


async def _git_branch(workspace: Workspace) -> str:
    """Return the current branch, or an empty text."""
    result = await workspace.run_program(
        ["git", "branch", "--show-current"], timeout_seconds=_TIMEOUT_SECONDS
    )

    return result.output.strip() if result.exit_code == 0 else ""


async def _project_instructions(workspace: Workspace) -> str:
    """Return the project's instructions for agents, or an empty text."""
    for name in _INSTRUCTION_FILES:
        try:
            content = await workspace.read_file(name)
        except ToolExecutionError:
            continue

        text = content.decode("utf-8-sig", "replace").strip()

        if len(text) <= MAXIMUM_INSTRUCTION_CHARACTERS:
            return text

        return f"{text[:MAXIMUM_INSTRUCTION_CHARACTERS]}\n\n[Cut here; the rest is in {name}.]"

    return ""
