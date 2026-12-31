"""The ``Workspace`` protocol: a folder of code, and the machine it is on.

Contract
--------
Public names:
- ``ResolvedPath``: a frozen, slotted dataclass ``{path, is_inside, is_secret}``: an absolute
  path with ``/`` separators, whether it lies in the workspace, and whether it is a ``.env``
  file. Links are followed first, so a link cannot hide where it points.
- ``ProgramResult``: a frozen, slotted dataclass ``{output, ending, exit_code}``.
  - ``output``: what the program printed, errors included, in the order it came; bytes that are
    not UTF-8 are replaced;
  - ``ending``: ``"finished"``, ``"timed_out"`` or ``"too_much_output"``; the last two were
    killed, with every process they started;
  - ``exit_code``: ``None`` unless it finished.
- ``Workspace``: the protocol.
  - ``root``: the folder, absolute, with ``/`` separators; programs start there;
  - ``platform``: what the model is told the machine is, for example ``Windows (Git Bash)``;
  - ``is_disposable``: whether nothing is lost when the whole machine is, as with a container;
  - ``resolve(path)``: a relative path is relative to ``root``. It never fails: the path may not
    exist;
  - ``run_script(script, *, timeout_seconds)``: runs ``script`` in bash, exactly as written;
  - ``run_program(arguments, *, timeout_seconds)``: runs one program without a shell;
  - ``read_file(path)`` and ``write_file(path, content)``: whole files, as bytes. Writing
    creates missing folders.

Errors: ``ToolExecutionError``, which the model can act on, when a program cannot start or a file
cannot be read or written. Cancelling a run kills the program and everything it started.

This module does NOT decide what is allowed (``conversation.permissions`` does).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True, slots=True)
class ResolvedPath:
    """An absolute path, and what matters about it."""

    path: str
    is_inside: bool
    is_secret: bool


@dataclass(frozen=True, slots=True)
class ProgramResult:
    """What a program printed, and how it ended."""

    output: str
    ending: Literal["finished", "timed_out", "too_much_output"]
    exit_code: int | None


class Workspace(Protocol):
    """A folder of code on some machine."""

    @property
    def root(self) -> str:
        """The folder, absolute."""
        ...

    @property
    def platform(self) -> str:
        """What the model is told the machine is."""
        ...

    @property
    def is_disposable(self) -> bool:
        """Whether nothing is lost when the whole machine is."""
        ...

    def resolve(self, path: str) -> ResolvedPath:
        """Return ``path`` as an absolute path, with its links followed."""
        ...

    async def run_script(self, script: str, *, timeout_seconds: float) -> ProgramResult:
        """Run ``script`` in bash, from the workspace's root."""
        ...

    async def run_program(
        self, arguments: Sequence[str], *, timeout_seconds: float
    ) -> ProgramResult:
        """Run one program without a shell, from the workspace's root."""
        ...

    async def read_file(self, path: str) -> bytes:
        """Return the content of the file at ``path``."""
        ...

    async def write_file(self, path: str, content: bytes) -> None:
        """Make ``content`` the content of the file at ``path``."""
        ...
