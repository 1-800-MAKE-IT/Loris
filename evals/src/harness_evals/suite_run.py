"""Runs a suite: every task solved, then graded, one at a time.

Contract
--------
- ``SuiteRun``: a frozen, slotted dataclass with all a run needs: ``benchmark_file``, ``docker``,
  ``evaluation``, ``provider_settings``, ``record`` (a ``RunRecord``), ``folder``,
  ``keeps_images`` and ``report``, which gets a line of progress.
- ``async run_suite(run) -> tuple[TaskResult, ...]``. A stopped run goes on where it was: a task
  with a result is left alone, and one that was solved but not graded is only graded, which is
  free. An attempt that was stopped is kept aside and made again. No task starts that could pass
  the cost limit of the suite: what every attempt cost, plus the cap of one task.

Errors: ``ConfigurationError`` when the folder holds a run of another version, or the settings
have no cost cap for a task. An error that says nothing about the harness, such as no connection
or no score, is reported and leaves its task without a result; the others still run, and a
``ConfigurationError`` at the end says how many are missing.

This module does NOT decide how a task is solved or graded.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from base_harness.errors import ConfigurationError, HarnessError
from base_harness.providers import ProviderSettings
from harness_evals.benchmark_tasks import BenchmarkTask, load_tasks, short_name
from harness_evals.docker import Docker
from harness_evals.evaluation_settings import EvaluationSettings
from harness_evals.grading import grade, prepare_judge
from harness_evals.run_records import (
    ATTEMPT_FILE,
    RESULT_FILE,
    RUN_FILE,
    Attempt,
    RunRecord,
    TaskResult,
    money_spent,
    read_record,
    results_of,
    write_record,
)
from harness_evals.solving import solve


@dataclass(frozen=True, slots=True)
class SuiteRun:
    """Everything a run needs."""

    benchmark_file: Path
    docker: Docker
    evaluation: EvaluationSettings
    provider_settings: ProviderSettings
    record: RunRecord
    folder: Path
    keeps_images: bool
    report: Callable[[str], None]

    def tasks(self) -> list[BenchmarkTask]:
        """Load and check every task of the suite before anything is paid for."""
        identifiers = self.evaluation.suites[self.record.suite]

        return load_tasks(self.benchmark_file, identifiers, self.evaluation.benchmark_sha256)


async def run_suite(run: SuiteRun) -> tuple[TaskResult, ...]:
    """Run the tasks that have no result yet, and return all results."""
    task_limit = run.record.settings.turn_budget.max_estimated_cost

    if task_limit is None:
        raise ConfigurationError("The settings have no max_estimated_cost for a task.")

    tasks = run.tasks()
    _open_run_folder(run)
    await run.docker.require_running()
    await prepare_judge(run.docker)

    missing = 0

    for task in tasks:
        folder = run.folder / short_name(task.identifier)

        if (folder / RESULT_FILE).is_file():
            continue

        spent = money_spent(run.folder)

        if _finished_attempt(folder) is None and (
            spent + task_limit > run.evaluation.suite_cost_limit
        ):
            run.report(f"Stopped: ${spent:.2f} spent, and one more task could pass the limit.")
            break

        try:
            await _run_task(run, task, folder)
        except (HarnessError, OSError) as error:
            missing += 1
            run.report(f"{folder.name}: no result: {error}")

    if missing:
        raise ConfigurationError(
            f"{missing} tasks have no result.", hint="The same command tries them again."
        )

    return results_of(run.folder)


async def _run_task(run: SuiteRun, task: BenchmarkTask, folder: Path) -> None:
    """Solve a task, unless that is done, and grade it."""
    run.report(f"{folder.name}: working")
    await run.docker.pull(task.image)
    attempt = _finished_attempt(folder)

    # ---- 1. The paid part ----
    if attempt is None:
        attempt = await solve(
            task,
            docker=run.docker,
            provider_settings=run.provider_settings,
            settings=run.record.settings,
            folder=_emptied(folder),
        )

    # ---- 2. The free part ----
    result = await _grade_attempt(run, task, attempt, folder)
    outcome = "passed" if result.passed else "failed"
    run.report(f"{folder.name}: {outcome}, {attempt.ending}, ${attempt.estimated_cost:.3f}")


def _finished_attempt(folder: Path) -> Attempt | None:
    """Return the attempt in ``folder``, unless there is none or it was stopped."""
    path = folder / ATTEMPT_FILE

    if not path.is_file():
        return None

    attempt = read_record(path, Attempt)

    return None if attempt.ending == "stopped" else attempt


def _emptied(folder: Path) -> Path:
    """Return ``folder``, new and empty; what a stopped attempt left there is moved aside."""
    if folder.exists():
        number = len(list(folder.parent.glob(f"{folder.name}-stopped-*"))) + 1
        folder.rename(folder.with_name(f"{folder.name}-stopped-{number}"))

    folder.mkdir()

    return folder


async def _grade_attempt(
    run: SuiteRun, task: BenchmarkTask, attempt: Attempt, folder: Path
) -> TaskResult:
    """Grade an attempt and write its result."""
    started_at = time.monotonic()
    passed = await grade(
        task,
        (folder / "model.patch").read_bytes(),
        docker=run.docker,
        minutes=run.evaluation.grade_minutes,
        folder=folder,
    )
    result = TaskResult(
        identifier=task.identifier,
        passed=passed,
        grade_seconds=time.monotonic() - started_at,
        attempt=attempt,
    )
    write_record(folder / RESULT_FILE, result)

    if not run.keeps_images:
        await run.docker.remove_image(task.image)

    return result


def _open_run_folder(run: SuiteRun) -> None:
    """Create the run's folder, or check that it belongs to the same run."""
    run.folder.mkdir(parents=True, exist_ok=True)
    path = run.folder / RUN_FILE

    if path.is_file() and read_record(path, RunRecord) != run.record:
        raise ConfigurationError(
            f"{run.folder} holds a run of another version or with other settings.",
            hint="Choose another label.",
        )

    write_record(path, run.record)
