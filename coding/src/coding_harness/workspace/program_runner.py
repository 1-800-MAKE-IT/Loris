"""Runs one program to its end, a time limit or an output limit, and never hangs.

Contract
--------
- ``async run_to_end(arguments, *, folder, environment, timeout_seconds) -> ProgramResult``:
  runs the program in ``folder`` with exactly ``environment``.
  - It gets no input, so a program that asks a question sees the end of its input.
  - It prints into a temporary file, errors included. A pipe would stay open, and hang the
    reader, for as long as any process started in the background lives.
  - It is over when the program itself ends; what it left in the background goes on.
  - Past ``timeout_seconds``, or ``MAXIMUM_OUTPUT_BYTES`` of output, all of it is killed.
  - Of more output than that, the first and last halves of the maximum are returned: errors
    come last.

Errors: ``ToolExecutionError`` when the program cannot start. When the caller is cancelled, all
of it is killed and the cancellation goes on.

Limit: what a background process prints later is neither read nor limited, and its file stays
until the system clears its temporary folder.

This module does NOT find programs or build the environment.
"""

import asyncio
import contextlib
import os
import tempfile
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Final, Literal

from base_harness.errors import ToolExecutionError
from coding_harness.workspace.process_tree import START_OPTIONS, ProcessTree
from coding_harness.workspace.workspace import ProgramResult

MAXIMUM_OUTPUT_BYTES: Final = 20_000_000

_CHECK_INTERVAL_SECONDS: Final = 0.2


async def run_to_end(
    arguments: Sequence[str],
    *,
    folder: Path,
    environment: Mapping[str, str],
    timeout_seconds: float,
) -> ProgramResult:
    """Run the program and return what it printed and how it ended."""
    descriptor, name = tempfile.mkstemp(prefix="coding-harness-output-")
    output_path = Path(name)

    try:
        # ---- 1. Start ----
        try:
            process = await asyncio.create_subprocess_exec(
                *arguments,
                cwd=folder,
                env=environment,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=descriptor,
                stderr=descriptor,
                **START_OPTIONS,
            )
        except (OSError, ValueError) as error:  # ValueError: a null character
            raise ToolExecutionError(f"{arguments[0]} could not start: {error}") from error
        finally:
            os.close(descriptor)

        # ---- 2. Wait, within the limits ----
        tree = ProcessTree(process.pid)

        try:
            ending = await _wait(process, output_path, timeout_seconds)

            if ending != "finished":
                tree.kill()
                await process.wait()
        except asyncio.CancelledError:
            tree.kill()
            await process.wait()
            raise
        finally:
            tree.close()

        # ---- 3. What it printed ----
        output = _read_output(output_path).decode("utf-8", "replace")

        return ProgramResult(output, ending, process.returncode if ending == "finished" else None)

    finally:
        # A background process may still hold the file; Windows then refuses to delete it.
        with contextlib.suppress(PermissionError):
            output_path.unlink()


async def _wait(
    process: asyncio.subprocess.Process, output_path: Path, timeout_seconds: float
) -> Literal["finished", "timed_out", "too_much_output"]:
    """Wait for the program to end or to pass a limit."""
    deadline = time.monotonic() + timeout_seconds

    while True:
        try:
            await asyncio.wait_for(process.wait(), _CHECK_INTERVAL_SECONDS)
        except TimeoutError:
            if output_path.stat().st_size > MAXIMUM_OUTPUT_BYTES:
                return "too_much_output"

            if time.monotonic() > deadline:
                return "timed_out"
        else:
            return "finished"


def _read_output(path: Path) -> bytes:
    """Return the output, or its first and last parts when it is over the maximum."""
    size = path.stat().st_size

    if size <= MAXIMUM_OUTPUT_BYTES:
        return path.read_bytes()

    half = MAXIMUM_OUTPUT_BYTES // 2

    with path.open("rb") as file:
        start = file.read(half)
        file.seek(size - half)

        return start + file.read(half)
