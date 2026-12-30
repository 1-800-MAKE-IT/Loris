"""Containers, through the ``docker`` command line.

Contract
--------
- ``Docker(program=("docker",))``: ``program`` is the command; tests give a fake one.
  - ``async run(arguments, *, stdin=b"", timeout_seconds) -> CommandResult``;
  - ``async require_running()``: ``ConfigurationError`` when Docker is missing or not started;
  - ``async pull(image)`` and ``async remove_image(image)``. Cleaning up is an attempt only: a
    failure costs disk space, and must never cost a result;
  - ``container(task, *, has_network)``: an async context manager that yields a ``Container`` of
    the task's image, with the processors and memory the task asks for. It is always removed;
    should even this program be killed, the container ends by itself after some hours.
- ``Container``: ``async run(arguments, *, stdin=b"", timeout_seconds) -> CommandResult`` runs a
  program inside, ``async copy_in(folder, target)`` copies a folder's content into it.
- ``CommandResult``: ``{exit_code, output, errors}``, the last two as bytes.
- ``DockerError``: Docker itself failed, a command took too long, or a container did not start.

Nothing of the host's environment is passed on, so no key can enter a container.

This module does NOT know what runs in a container.
"""

import asyncio
import contextlib
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from base_harness.errors import ConfigurationError
from harness_evals.benchmark_tasks import BenchmarkTask

_PULL_SECONDS: Final = 3_600
_QUICK_SECONDS: Final = 120
_LIFETIME: Final = "4h"

# No program waits for a person, and git accepts a folder that another user owns.
_VARIABLES: Final = {
    "PAGER": "cat",
    "GIT_PAGER": "cat",
    "GIT_EDITOR": "true",
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_CONFIG_COUNT": "1",
    "GIT_CONFIG_KEY_0": "safe.directory",
    "GIT_CONFIG_VALUE_0": "*",
}


class DockerError(ConfigurationError):
    """Docker did not do what it was asked."""


@dataclass(frozen=True, slots=True)
class CommandResult:
    """How a command ended, and what it printed."""

    exit_code: int
    output: bytes
    errors: bytes


class Docker:
    """The ``docker`` command."""

    def __init__(self, program: Sequence[str] = ("docker",)) -> None:
        self._program = tuple(program)

    async def run(
        self, arguments: Sequence[str], *, stdin: bytes = b"", timeout_seconds: float
    ) -> CommandResult:
        """Run ``docker`` with ``arguments``, whatever its exit code."""
        process = await asyncio.create_subprocess_exec(
            *self._program,
            *arguments,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        try:
            async with asyncio.timeout(timeout_seconds):
                output, errors = await process.communicate(stdin)
        except TimeoutError as error:
            raise DockerError(f"docker {arguments[0]} took over {timeout_seconds:g} s.") from error
        finally:
            if process.returncode is None:
                process.kill()

        return CommandResult(process.returncode or 0, output, errors)

    async def _run_checked(self, arguments: Sequence[str], *, timeout_seconds: float) -> str:
        """Run ``docker`` and return its output; failing is an error."""
        result = await self.run(arguments, timeout_seconds=timeout_seconds)

        if result.exit_code != 0:
            reason = result.errors.decode("utf-8", "replace").strip()
            raise DockerError(f"docker {arguments[0]} failed: {reason}")

        return result.output.decode("utf-8", "replace").strip()

    async def require_running(self) -> None:
        """Refuse to go on without a working Docker."""
        try:
            await self._run_checked(["info"], timeout_seconds=_QUICK_SECONDS)
        except (OSError, DockerError) as error:
            raise ConfigurationError(
                f"Docker does not answer: {error}", hint="Install and start Docker Desktop."
            ) from error

    # ---- Images ----

    async def pull(self, image: str) -> None:
        """Fetch ``image``, unless it is already here."""
        await self._run_checked(["pull", "--quiet", image], timeout_seconds=_PULL_SECONDS)

    async def remove_image(self, image: str) -> None:
        """Free the disk space of ``image``."""
        await self._clean_up(["image", "rm", image])

    async def _clean_up(self, arguments: Sequence[str]) -> None:
        """Run a command whose failure does not matter."""
        with contextlib.suppress(DockerError, OSError):
            await self.run(arguments, timeout_seconds=_QUICK_SECONDS)

    # ---- Containers ----

    @asynccontextmanager
    async def container(
        self, task: BenchmarkTask, *, has_network: bool
    ) -> AsyncIterator["Container"]:
        """Start a container that waits for commands, and remove it at the end."""
        variables = [
            option for name, value in _VARIABLES.items() for option in ("--env", f"{name}={value}")
        ]
        identifier = await self._run_checked(
            [
                *("run", "--detach", "--init", "--rm"),
                *("--network", "bridge" if has_network else "none"),
                *("--cpus", str(task.processors), "--memory", f"{task.memory_megabytes}m"),
                *variables,
                *("--entrypoint", "sleep", task.image, _LIFETIME),
            ],
            timeout_seconds=_QUICK_SECONDS,
        )

        try:
            yield Container(self, identifier)
        finally:
            await self._clean_up(["rm", "--force", "--volumes", identifier])


@dataclass(frozen=True, slots=True)
class Container:
    """A running container."""

    docker: Docker
    identifier: str

    async def run(
        self, arguments: Sequence[str], *, stdin: bytes = b"", timeout_seconds: float
    ) -> CommandResult:
        """Run a program inside, as the image's user."""
        return await self.docker.run(
            ["exec", "--interactive", self.identifier, *arguments],
            stdin=stdin,
            timeout_seconds=timeout_seconds,
        )

    async def copy_in(self, folder: Path, target: str) -> None:
        """Copy the content of ``folder`` into the new folder ``target``."""
        await self.run(["mkdir", "-p", target], timeout_seconds=_QUICK_SECONDS)
        result = await self.docker.run(
            ["cp", f"{folder}/.", f"{self.identifier}:{target}"], timeout_seconds=_QUICK_SECONDS
        )

        if result.exit_code != 0:
            reason = result.errors.decode("utf-8", "replace").strip()
            raise DockerError(f"{folder} could not be copied into the container: {reason}")
