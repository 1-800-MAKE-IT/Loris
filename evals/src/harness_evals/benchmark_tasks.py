"""Reads one task of SWE-bench Pro V2 from a clone of the benchmark.

Contract
--------
- ``BenchmarkTask``: a frozen, slotted dataclass ``{identifier, instruction, image, folder,
  processors, memory_megabytes}``. ``folder`` holds the task's files; its ``tests`` and
  ``solution`` must never enter a container the agent works in.
- ``short_name(identifier) -> str``: ``vuls-ca3f6b1``, for the folders of a run: Windows allows
  paths of 259 characters only.
- ``load_task(benchmark_folder, identifier) -> BenchmarkTask``: ``benchmark_folder`` is the
  clone's ``v2`` folder. Every file of the task is first checked against ``SHA256SUMS``.

Errors: ``ConfigurationError`` when the folder or the task is missing, or a file differs. The
usual cause on Windows is git changing line endings, which breaks every grading script.

This module does NOT run anything.
"""

import tomllib
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from base_harness.errors import ConfigurationError


@dataclass(frozen=True, slots=True)
class BenchmarkTask:
    """One task, and the machine it needs."""

    identifier: str
    instruction: str
    image: str
    folder: Path
    processors: int
    memory_megabytes: int


def short_name(identifier: str) -> str:
    """Return the project and the start of the commit."""
    project, _, commit = identifier.rpartition("__")[2].partition("-")

    return f"{project}-{commit[:7]}" if commit else project


def load_task(benchmark_folder: Path, identifier: str) -> BenchmarkTask:
    """Return the task ``identifier``, once its files are checked."""
    folder = benchmark_folder / "tasks" / identifier
    _require_unchanged(benchmark_folder, f"tasks/{identifier}/")

    environment = tomllib.loads((folder / "task.toml").read_text(encoding="utf-8"))["environment"]

    return BenchmarkTask(
        identifier=identifier,
        instruction=(folder / "instruction.md").read_text(encoding="utf-8"),
        image=environment["docker_image"],
        folder=folder,
        processors=environment["cpus"],
        memory_megabytes=environment["memory_mb"],
    )


def _require_unchanged(benchmark_folder: Path, prefix: str) -> None:
    """Refuse a task whose files are not the published ones."""
    sums_file = benchmark_folder / "SHA256SUMS"

    if not sums_file.is_file():
        raise ConfigurationError(f"{benchmark_folder} is not the benchmark's v2 folder.")

    lines = sums_file.read_text(encoding="utf-8").splitlines()
    sums = [line.split("  ", 1) for line in lines if f"  {prefix}" in line]

    if not sums:
        raise ConfigurationError(f"The benchmark has no {prefix}.")

    for expected, name in sums:
        path = benchmark_folder / name

        if not path.is_file() or sha256(path.read_bytes()).hexdigest() != expected:
            raise ConfigurationError(
                f"{name} is not the published file.",
                hint="Clone the benchmark again with: git clone -c core.autocrlf=false",
            )
