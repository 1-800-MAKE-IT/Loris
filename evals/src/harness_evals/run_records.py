"""What is kept of a run, in one folder.

Contract
--------
A run is ``<folder>/run.json`` (a ``RunRecord``) and one folder per task, named after it:

    result.json        ``TaskResult``; it exists only once the task is solved and graded
    instruction.md     what the agent was asked
    conversation.txt   all that was said, every tool result in full (``conversation_text``)
    model.patch        what the agent changed
    grader.txt         what the grading script printed; tests.txt: what the tests printed
    diagnosis.json     from ``diagnose``
    home/              the stored chat; ``coding-harness`` can open it

- ``RunRecord``: ``{label, suite, harness_commit, provider, settings}``. A run goes on only with
  the same record, so that all its results belong to one version of the harness.
- ``TaskResult``: ``{identifier, passed, ending, error, estimated_cost, model_calls,
  context_tokens, solve_seconds, grade_seconds}``. ``ending`` says how solving stopped; a task
  that reached a limit is graded too.
- ``read_record`` and ``write_record`` for all of them; ``results_of(folder)``.

This module does NOT run anything.
"""

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from base_harness.config import HarnessDataModel
from base_harness.types import text_of_message, tool_calls_in_message
from coding_harness.application import CodingSettings
from coding_harness.chats import Turn

RESULT_FILE = "result.json"
RUN_FILE = "run.json"


class RunRecord(HarnessDataModel):
    """What a run measured."""

    label: str
    suite: str
    harness_commit: str
    provider: str
    settings: CodingSettings


class TaskResult(HarnessDataModel):
    """How one task went."""

    identifier: str
    passed: bool
    ending: Literal["finished", "time_limit", "budget", "model_error"]
    error: str | None
    estimated_cost: float
    model_calls: int
    context_tokens: int
    solve_seconds: float
    grade_seconds: float


# ---- Files ----


def write_record(path: Path, record: BaseModel) -> None:
    """Write ``record`` as JSON."""
    path.write_text(record.model_dump_json(indent=2) + "\n", encoding="utf-8")


def read_record[RecordT: BaseModel](path: Path, record_type: type[RecordT]) -> RecordT:
    """Read a record that ``write_record`` wrote."""
    return record_type.model_validate_json(path.read_text(encoding="utf-8"), strict=True)


def results_of(run_folder: Path) -> tuple[TaskResult, ...]:
    """Return the results of the tasks that are done, by identifier."""
    return tuple(
        read_record(path, TaskResult) for path in sorted(run_folder.glob(f"*/{RESULT_FILE}"))
    )


# ---- The conversation, for a person or an agent to read ----


def conversation_text(turns: Sequence[Turn]) -> str:
    """Return a chat as plain text, each entry under a numbered heading."""
    entries = [entry for turn in turns for entry in turn.entries]
    parts: list[str] = []

    for number, entry in enumerate(entries, start=1):
        parts.append(f"===== {number}. {entry['origin']} =====")

        if text := text_of_message(entry["message"]):
            parts.append(text)

        for call in tool_calls_in_message(entry["message"]):
            parts.append(f"--> {call.tool_name}")
            parts.append(_arguments_text(call.arguments))

        for block in entry["message"]["content"]:
            if block["type"] == "tool_result":
                parts.append(block["content"])

    return "\n".join(parts) + "\n"


def _arguments_text(arguments: Mapping[str, object] | str) -> str:
    """Return a call's arguments, with real line breaks so that a search finds lines."""
    if isinstance(arguments, str):
        return arguments

    return json.dumps(dict(arguments), indent=2, ensure_ascii=False).replace("\\n", "\n")
