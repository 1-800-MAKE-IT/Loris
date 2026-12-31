"""``LocalWorkspace``: a folder on this machine.

Contract
--------
``class LocalWorkspace(root: Path, *, hidden_variables: Collection[str])`` is a ``Workspace``:
- ``root`` is made absolute with its links followed. It must be a folder.
- Scripts run in bash. On Windows that is Git's own, found beside ``git``; the ``bash`` in
  ``System32`` is a different system with other paths. A script goes through a temporary file:
  Windows changes backslashes in a command line and limits its length.
- Programs get this process's environment without ``hidden_variables`` (the API keys), and with
  pagers and password prompts off.
- On Windows every path is read as Git Bash reads it, so that the file tools and a script mean
  the same file: ``/c/code`` is ``C:/code`` and ``/tmp`` is the user's temporary folder.

Errors: ``ConfigurationError`` from the constructor when ``root`` is not a folder or bash is
missing. File errors become ``ToolExecutionError`` with the system's own words.

This module does NOT limit what may be read, written or run (``conversation.permissions`` does).
"""

import asyncio
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Collection, Sequence
from pathlib import Path

from base_harness.errors import ConfigurationError, ToolExecutionError
from loris.workspace.program_runner import run_to_end
from loris.workspace.secret_files import is_secret_file
from loris.workspace.workspace import ProgramResult, ResolvedPath

_IS_WINDOWS = os.name == "nt"
_GIT_BASH_DRIVE = re.compile(r"^/([a-zA-Z])(?=/|$)")
_GIT_BASH_TEMPORARY = re.compile(r"^/tmp(?=/|$)")

# Nothing may wait for a person: no pager, no editor, no password.
_QUIET_VARIABLES = {
    "PAGER": "cat",
    "GIT_PAGER": "cat",
    "GIT_EDITOR": "true",
    "GIT_TERMINAL_PROMPT": "0",
}


class LocalWorkspace:
    """A folder on this machine, with bash."""

    def __init__(self, root: Path, *, hidden_variables: Collection[str]) -> None:
        if not root.is_dir():
            raise ConfigurationError(f"The workspace {root} is not a folder.")

        self._root = root.resolve()
        self._bash = _find_bash()

        # Windows ignores the case of variable names and lists them in capitals.
        hidden = {name.upper() for name in hidden_variables}
        self._environment = {
            name: value for name, value in os.environ.items() if name.upper() not in hidden
        } | _QUIET_VARIABLES

    @property
    def root(self) -> str:
        """The folder, absolute."""
        return self._root.as_posix()

    @property
    def platform(self) -> str:
        """The system's name."""
        return "Windows (Git Bash)" if _IS_WINDOWS else sys.platform

    @property
    def is_disposable(self) -> bool:
        """Somebody depends on this machine."""
        return False

    # ---- Paths ----

    def resolve(self, path: str) -> ResolvedPath:
        """Return ``path`` as an absolute path, with its links followed."""
        resolved = self._absolute(path).resolve()

        return ResolvedPath(
            resolved.as_posix(),
            is_inside=resolved.is_relative_to(self._root),
            is_secret=is_secret_file(path) or is_secret_file(resolved.as_posix()),
        )

    def _absolute(self, path: str) -> Path:
        """Return ``path`` as an absolute path of this system."""
        if _IS_WINDOWS:
            path = _GIT_BASH_DRIVE.sub(r"\1:/", path)
            path = _GIT_BASH_TEMPORARY.sub(lambda _: tempfile.gettempdir(), path)

        return self._root / path

    # ---- Programs ----

    async def run_script(self, script: str, *, timeout_seconds: float) -> ProgramResult:
        """Run ``script`` in bash, from the workspace's root."""
        with tempfile.TemporaryDirectory(
            prefix="loris-script-", ignore_cleanup_errors=True
        ) as folder:
            script_path = Path(folder) / "script.sh"
            script_path.write_text(script, encoding="utf-8", newline="\n")

            return await self.run_program(
                [self._bash, script_path.as_posix()], timeout_seconds=timeout_seconds
            )

    async def run_program(
        self, arguments: Sequence[str], *, timeout_seconds: float
    ) -> ProgramResult:
        """Run one program without a shell, from the workspace's root."""
        return await run_to_end(
            arguments,
            folder=self._root,
            environment=self._environment,
            timeout_seconds=timeout_seconds,
        )

    # ---- Files ----

    async def read_file(self, path: str) -> bytes:
        """Return the content of the file at ``path``."""
        file_path = self._absolute(path)

        # Windows would say only "Permission denied".
        if file_path.is_dir():
            raise ToolExecutionError(f"{path} is a folder.")

        try:
            return await asyncio.to_thread(file_path.read_bytes)
        except (OSError, ValueError) as error:  # ValueError: a null character
            raise ToolExecutionError(f"{path} could not be read: {_reason(error)}.") from error

    async def write_file(self, path: str, content: bytes) -> None:
        """Make ``content`` the content of the file at ``path``, creating its folders."""
        file_path = self._absolute(path)

        try:
            file_path.parent.mkdir(parents=True, exist_ok=True)
            await asyncio.to_thread(file_path.write_bytes, content)
        except (OSError, ValueError) as error:
            raise ToolExecutionError(f"{path} could not be written: {_reason(error)}.") from error


def _reason(error: OSError | ValueError) -> str:
    """Return the system's own words, without its error number and path."""
    return (error.strerror if isinstance(error, OSError) else None) or str(error)


# ---- Bash ----


def _find_bash() -> str:
    """Return the path of bash; on Windows, of Git's own."""
    if not _IS_WINDOWS:
        found = shutil.which("bash")
    else:
        git = shutil.which("git")
        folders = Path(git).parents if git else ()
        candidates = (folder / "bin" / "bash.exe" for folder in folders)
        found = next((str(path) for path in candidates if path.is_file()), None)

    if found is None:
        raise ConfigurationError(
            "bash was not found.",
            hint="Install Git for Windows, which includes it." if _IS_WINDOWS else "Install bash.",
        )

    return found
