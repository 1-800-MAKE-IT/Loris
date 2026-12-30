"""Workspace: the one way the coding tools touch a machine: run programs, read and write files.

Contract
--------
Re-exports, from its modules:
- ``workspace.py``: ``Workspace`` (the protocol), ``ResolvedPath`` and ``ProgramResult``;
- ``local_workspace.py``: ``LocalWorkspace``, this machine;
- ``restricted_workspace.py``: ``RestrictedWorkspace``, a read-only view of another one;
- ``secret_files.py``: ``is_secret_file``.

Layer 1 of the coding harness. The benchmark brings its own ``Workspace``, which works inside a
container; nothing above this package knows the difference.
"""

from coding_harness.workspace.local_workspace import LocalWorkspace
from coding_harness.workspace.restricted_workspace import RestrictedWorkspace
from coding_harness.workspace.secret_files import is_secret_file
from coding_harness.workspace.workspace import ProgramResult, ResolvedPath, Workspace

__all__ = [
    "LocalWorkspace",
    "ProgramResult",
    "ResolvedPath",
    "RestrictedWorkspace",
    "Workspace",
    "is_secret_file",
]
