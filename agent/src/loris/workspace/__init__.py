"""Workspace: the one way the coding tools touch a machine: run programs, read and write files.

Contract
--------
Re-exports, from its modules:
- ``workspace.py``: ``Workspace`` (the protocol), ``ResolvedPath`` and ``ProgramResult``;
- ``local_workspace.py``: ``LocalWorkspace``, this machine;
- ``restricted_workspace.py``: ``RestrictedWorkspace``, a read-only view of another one;
- ``secret_files.py``: ``is_secret_file``;
- ``notes_folder.py``: ``NOTES_FOLDER``, ``is_note`` and ``keep_notes_out_of_git``.

Layer 1 of the coding harness. The benchmark brings its own ``Workspace``, which works inside a
container; nothing above this package knows the difference.
"""

from loris.workspace.local_workspace import LocalWorkspace
from loris.workspace.notes_folder import NOTES_FOLDER, is_note, keep_notes_out_of_git
from loris.workspace.restricted_workspace import RestrictedWorkspace
from loris.workspace.secret_files import is_secret_file
from loris.workspace.workspace import ProgramResult, ResolvedPath, Workspace

__all__ = [
    "NOTES_FOLDER",
    "LocalWorkspace",
    "ProgramResult",
    "ResolvedPath",
    "RestrictedWorkspace",
    "Workspace",
    "is_note",
    "is_secret_file",
    "keep_notes_out_of_git",
]
