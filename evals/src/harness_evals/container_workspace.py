"""``ContainerWorkspace``: the harness's tools, working inside a container.

Contract
--------
- ``ContainerWorkspace(container, root)``: a ``Workspace`` whose files and programs are all in
  the container. The harness, its model calls and its key stay outside.
- ``async open_repository(container) -> ContainerWorkspace``: over the task's repository, which is
  ``/app`` in most images and ``/testbed`` in some.

It behaves like ``LocalWorkspace``: no input, one output with errors in order, a time limit that
kills all of a program, at most ``_MAXIMUM_OUTPUT_BYTES`` of output, and a program ends when it
ends, whatever it left in the background. All of that happens inside, in ``_RUNNER``: killing
``docker exec`` would leave the program running.

One difference: ``resolve`` does not follow links, because it cannot ask the container without
waiting. Here nothing depends on it: there are no secrets inside and nobody approves calls.

This module does NOT start containers (``docker.py`` does).
"""

import posixpath
import time
from collections.abc import Sequence
from itertools import count
from typing import Final

from base_harness.errors import ToolExecutionError
from harness_evals.docker import CommandResult, Container, DockerError
from loris.workspace import ProgramResult, ResolvedPath

_MAXIMUM_OUTPUT_BYTES: Final = 20_000_000
_QUICK_SECONDS: Final = 120
_KILLED_BY_TIMEOUT: Final = (124, 137)

# Prints what the program printed, then a line with its exit code and the size of its output.
_RUNNER: Final = """
seconds=$1; limit=$2; root=$3; shift 3
cd "$root" || exit 1
output=$(mktemp)
timeout -k 5 "$seconds" "$@" >"$output" 2>&1 </dev/null &
program=$!
(
  while sleep 1; do
    [ "$(stat -c %s "$output")" -gt "$limit" ] && kill "$program" && break
  done
) >/dev/null 2>&1 </dev/null &
watcher=$!
wait "$program"; code=$?
kill "$watcher"
size=$(stat -c %s "$output")
if [ "$size" -gt "$limit" ]; then
  head -c $((limit / 2)) "$output"; echo; tail -c $((limit / 2)) "$output"
else
  cat "$output"
fi
rm -f "$output"
printf '\\n%s %s' "$code" "$size"
"""
_READ_FILE: Final = (
    'cd "$1" && if [ -d "$2" ]; then echo "it is a folder" >&2; exit 1; fi; cat < "$2"'
)
_WRITE_FILE: Final = 'cd "$1" && mkdir -p "$(dirname "$2")" && cat > "$2"'


class ContainerWorkspace:
    """A folder in a container."""

    def __init__(self, container: Container, root: str) -> None:
        self._container = container
        self._root = root
        self._script_numbers = count(1)

    @property
    def root(self) -> str:
        """The folder, absolute."""
        return self._root

    @property
    def platform(self) -> str:
        """What the model is told the machine is."""
        return "Linux, without internet access"

    @property
    def is_disposable(self) -> bool:
        """A container is made for one task and thrown away."""
        return True

    def resolve(self, path: str) -> ResolvedPath:
        """Return ``path`` as an absolute path; links are not followed."""
        resolved = posixpath.normpath(posixpath.join(self._root, path))
        is_inside = posixpath.commonpath([self._root, resolved]) == self._root

        return ResolvedPath(resolved, is_inside=is_inside, is_secret=False)

    # ---- Programs ----

    async def run_script(self, script: str, *, timeout_seconds: float) -> ProgramResult:
        """Run ``script`` in bash, from the workspace's root."""
        # A script that is still running in the background must not be overwritten.
        path = f"/tmp/harness-script-{next(self._script_numbers)}.sh"
        await self.write_file(path, script.encode("utf-8"))

        return await self.run_program(["bash", path], timeout_seconds=timeout_seconds)

    async def run_program(
        self, arguments: Sequence[str], *, timeout_seconds: float
    ) -> ProgramResult:
        """Run one program without a shell, from the workspace's root."""
        limits = [f"{timeout_seconds:g}", str(_MAXIMUM_OUTPUT_BYTES)]
        started_at = time.monotonic()
        result = await self._run(
            ["bash", "-c", _RUNNER, "run", *limits, self._root, *arguments],
            timeout_seconds=timeout_seconds + _QUICK_SECONDS,
        )
        output, _, ending = result.output.rpartition(b"\n")

        if result.exit_code != 0:
            raise ToolExecutionError(f"The command could not run: {_reason(result)}")

        text = output.decode("utf-8", "replace")
        exit_code, size = (int(number) for number in ending.split())

        if size > _MAXIMUM_OUTPUT_BYTES:
            return ProgramResult(text, "too_much_output", None)

        if exit_code in _KILLED_BY_TIMEOUT and time.monotonic() - started_at >= timeout_seconds:
            return ProgramResult(text, "timed_out", None)

        return ProgramResult(text, "finished", exit_code)

    # ---- Files ----

    async def read_file(self, path: str) -> bytes:
        """Return the content of the file at ``path``."""
        result = await self._run(["bash", "-c", _READ_FILE, "read", self._root, path])

        if result.exit_code != 0:
            raise ToolExecutionError(f"{path} could not be read: {_reason(result)}")

        return result.output

    async def write_file(self, path: str, content: bytes) -> None:
        """Make ``content`` the content of the file at ``path``, creating its folders."""
        command = ["bash", "-c", _WRITE_FILE, "write", self._root, path]
        result = await self._run(command, stdin=content)

        if result.exit_code != 0:
            raise ToolExecutionError(f"{path} could not be written: {_reason(result)}")

    async def _run(
        self,
        arguments: Sequence[str],
        *,
        stdin: bytes = b"",
        timeout_seconds: float = _QUICK_SECONDS,
    ) -> CommandResult:
        """Run a program in the container; what the model caused is an error it can act on."""
        try:
            return await self._container.run(
                arguments, stdin=stdin, timeout_seconds=timeout_seconds
            )
        except (OSError, ValueError) as error:  # Too long for a command line, or a null character.
            raise ToolExecutionError(f"The command could not start: {error}") from error


def _reason(result: CommandResult) -> str:
    """Return what a failed command said."""
    return result.errors.decode("utf-8", "replace").strip()


async def open_repository(container: Container) -> ContainerWorkspace:
    """Return the workspace over the task's repository."""
    find = (
        "for folder in /app /testbed; do [ -d $folder/.git ] && echo $folder && exit; done; exit 1"
    )
    result = await container.run(["bash", "-c", find], timeout_seconds=_QUICK_SECONDS)

    if result.exit_code != 0:
        raise DockerError(f"The image has no repository in /app or /testbed. {_reason(result)}")

    return ContainerWorkspace(container, result.output.decode("utf-8").strip())
