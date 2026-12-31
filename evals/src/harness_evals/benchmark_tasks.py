"""The tasks of SWE-bench Verified: downloads them, and reads them from the downloaded file.

Contract
--------
- ``BenchmarkTask``: a frozen Pydantic model with the fields of the dataset that are used, under
  their published names. ``patch`` (the reference solution), ``eval_script`` and the names of the
  tests must never enter a container the agent works in. Two properties:
  - ``identifier``, such as ``django__django-11099``;
  - ``instruction``: what the agent is told, which is the issue and nothing else of the task.
- ``short_name(identifier) -> str``: ``django-11099``, for the folders of a run.
- ``async download_tasks(path, expected_sha256)``: writes all tasks to the file ``path``.
- ``load_tasks(path, identifiers, expected_sha256) -> list[BenchmarkTask]``, in that order.

Errors: ``ConfigurationError`` when the file or a task is missing, the download fails, or the
content is not the one that the suites were chosen from.

This module does NOT run anything.
"""

import json
from collections.abc import Sequence
from hashlib import sha256
from pathlib import Path
from typing import Any, Final, Literal

import httpx
from pydantic import BaseModel, ConfigDict

from base_harness.errors import ConfigurationError

_ROWS_ADDRESS: Final = "https://datasets-server.huggingface.co/rows"
_DATASET: Final[dict[str, str | int]] = {
    "dataset": "SWE-bench/SWE-bench_Verified",
    "config": "default",
    "split": "test",
}
_TASK_COUNT: Final = 500
_PAGE_SIZE: Final = 100  # The most that the server gives at once.

_INSTRUCTION: Final = """\
The repository in your working folder has the issue below. Resolve it by changing the code. Hidden \
tests will check the behaviour that the issue describes.

<issue>
{issue}
</issue>
"""


class BenchmarkTask(BaseModel):
    """One published task."""

    model_config = ConfigDict(frozen=True, strict=True, extra="ignore")

    instance_id: str
    repo: str
    version: str
    image: str
    problem_statement: str
    patch: str
    eval_script: str
    eval_type: Literal["pass_and_fail", "fail_only"]
    log_parser: str
    FAIL_TO_PASS: list[str]
    PASS_TO_PASS: list[str]

    @property
    def identifier(self) -> str:
        """The task's name."""
        return self.instance_id

    @property
    def instruction(self) -> str:
        """What the agent is told."""
        return _INSTRUCTION.format(issue=self.problem_statement.strip())


def short_name(identifier: str) -> str:
    """Return the project and the number of the task."""
    return identifier.rpartition("__")[2]


async def download_tasks(path: Path, expected_sha256: str) -> None:
    """Write the published tasks to ``path``."""
    rows: list[dict[str, Any]] = []

    try:
        async with httpx.AsyncClient(timeout=120) as client:
            for offset in range(0, _TASK_COUNT, _PAGE_SIZE):
                page = {**_DATASET, "offset": offset, "length": _PAGE_SIZE}
                response = await client.get(_ROWS_ADDRESS, params=page)
                rows += [item["row"] for item in response.raise_for_status().json()["rows"]]
    except httpx.HTTPError as error:
        raise ConfigurationError(f"The tasks could not be downloaded: {error}") from error

    content = json.dumps(rows, sort_keys=True).encode("utf-8")
    _require_published(content, expected_sha256)
    path.write_bytes(content)


def load_tasks(path: Path, identifiers: Sequence[str], expected_sha256: str) -> list[BenchmarkTask]:
    """Return the tasks with these identifiers."""
    content = path.read_bytes()
    _require_published(content, expected_sha256)
    rows = {row["instance_id"]: row for row in json.loads(content)}
    missing = [identifier for identifier in identifiers if identifier not in rows]

    if missing:
        raise ConfigurationError(f"The benchmark has no {', '.join(missing)}.")

    return [BenchmarkTask.model_validate(rows[identifier]) for identifier in identifiers]


def _require_published(content: bytes, expected_sha256: str) -> None:
    """Refuse tasks that are not those the suites were chosen from."""
    if sha256(content).hexdigest() != expected_sha256:
        raise ConfigurationError(
            "These are not the tasks that the suites were chosen from.",
            hint="Download them again with `fetch`. If that fails too, the dataset has changed.",
        )
