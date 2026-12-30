"""What is kept of a run, in one folder.

Contract
--------
A run is ``<folder>/run.json`` (a ``RunRecord``) and one folder per task, with its short name:

    attempt.json       ``Attempt``: written as soon as the paid part is over, however it ended
    result.json        ``TaskResult``: only once the attempt is graded
    instruction.md     what the agent was asked
    conversation.txt   all that was said, every tool result in full
    model.patch        what the agent changed
    grader.txt         what the grading script printed; tests.txt: what the tests printed
    diagnosis.json     from ``diagnose``
    home/              the stored chat; ``coding-harness`` can open it

An attempt that was stopped is moved to ``<short name>-stopped-<number>`` and kept: it was paid.

- ``RunRecord``: ``{label, suite, harness_commit, provider, settings}``. A run goes on only with
  the same record, so that all its results belong to one version of the harness.
- ``Attempt``: ``{ending, error, estimated_cost, model_calls, context_tokens, solve_seconds}``.
  ``stopped`` means that nothing can be said about the harness: Ctrl+C, no connection, no Docker.
  One that reached a limit is graded like one that finished.
- ``TaskResult``: ``{identifier, passed, grade_seconds, attempt}``.
- ``write_record`` and ``read_record``: any of them, as JSON. A write is complete or absent.
- ``results_of(folder)`` and ``money_spent(folder)``, which counts every attempt.

This module does NOT run anything, or write the conversation (``conversation_text.py`` does).
"""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from base_harness.config import HarnessDataModel
from coding_harness.application import CodingSettings

ATTEMPT_FILE = "attempt.json"
RESULT_FILE = "result.json"
RUN_FILE = "run.json"

type Ending = Literal["finished", "time_limit", "budget", "model_error", "stopped"]


class RunRecord(HarnessDataModel):
    """What a run measured."""

    label: str
    suite: str
    harness_commit: str
    provider: str
    settings: CodingSettings


class Attempt(HarnessDataModel):
    """How solving one task went, and what it cost."""

    ending: Ending
    error: str | None
    estimated_cost: float
    model_calls: int
    context_tokens: int
    solve_seconds: float


class TaskResult(HarnessDataModel):
    """A graded attempt."""

    identifier: str
    passed: bool
    grade_seconds: float
    attempt: Attempt


def write_record(path: Path, record: BaseModel) -> None:
    """Write ``record`` as JSON, completely or not at all."""
    unfinished = path.with_suffix(".unfinished")
    unfinished.write_text(record.model_dump_json(indent=2) + "\n", encoding="utf-8")
    unfinished.replace(path)


def read_record[RecordT: BaseModel](path: Path, record_type: type[RecordT]) -> RecordT:
    """Read a record that ``write_record`` wrote."""
    return record_type.model_validate_json(path.read_text(encoding="utf-8"), strict=True)


def results_of(run_folder: Path) -> tuple[TaskResult, ...]:
    """Return the results of the tasks that are graded, by name."""
    return tuple(
        read_record(path, TaskResult) for path in sorted(run_folder.glob(f"*/{RESULT_FILE}"))
    )


def money_spent(run_folder: Path) -> float:
    """Return what every attempt of a run cost, in USD."""
    return sum(
        read_record(path, Attempt).estimated_cost for path in run_folder.glob(f"*/{ATTEMPT_FILE}")
    )
