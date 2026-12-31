"""The folder for the agent's own notes: its state files, plans and scratchpads.

Contract
--------
- ``NOTES_FOLDER``: ``.loris/notes``, in the workspace root.
- ``is_note(file, workspace) -> bool``: whether the resolved ``file`` is in that folder. Links are
  followed by then, so neither a link in the folder nor one in its place makes another file a note.
- ``async keep_notes_out_of_git(workspace)``: puts a ``.gitignore`` in the folder that ignores all
  of it, itself included. It does nothing when there is one. ``search_files`` finds notes anyway.

Why a place of its own: the context of a model is short, so the agent must be able to write down
its state at any moment. Notes need no approval in any mode (``conversation/permissions.py``), and
never show up as a change to the user's project.

This module does NOT write notes (the ``write_file`` and ``edit_file`` tools do).
"""

from typing import Final

from base_harness.errors import ToolExecutionError
from loris.workspace.workspace import ResolvedPath, Workspace

NOTES_FOLDER: Final = ".loris/notes"

_IGNORE_FILE: Final = f"{NOTES_FOLDER}/.gitignore"


def is_note(file: ResolvedPath, workspace: Workspace) -> bool:
    """Return whether ``file`` is one of the agent's notes."""
    return _plain(file.path).startswith(f"{_plain(workspace.root)}/{NOTES_FOLDER}/")


async def keep_notes_out_of_git(workspace: Workspace) -> None:
    """Make git ignore the folder."""
    try:
        await workspace.read_file(_IGNORE_FILE)
    except ToolExecutionError:
        await workspace.write_file(_IGNORE_FILE, b"*\n")


def _plain(path: str) -> str:
    """Return the path with one kind of separator."""
    return path.replace("\\", "/").rstrip("/")
