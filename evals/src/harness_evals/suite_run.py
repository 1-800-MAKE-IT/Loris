"""Runs a suite: every task solved, then graded, one at a time.

Contract
--------
- ``SuiteRun``: a frozen, slotted dataclass with all a run needs: ``benchmark_folder``, ``docker``,
  ``evaluation``, ``provider_settings``, ``record`` (a ``RunRecord``), ``folder``,
  ``keeps_images`` and ``report``, which gets a line of progress.
- ``async run_suite(run) -> tuple[TaskResult, ...]``. A task with a result is not run again, so a
  stopped run goes on where it was. It stops before a task that could pass the cost limit of the
  suite: what was spent plus the cap of one task.
- ``async check_suite(run) -> bool``: grades each task's reference patch, which must pass, and an
  empty one, which must fail. No model is called.

Errors: ``ConfigurationError`` when the folder holds a run of another version, or the settings
have no cost cap for a task. An error that says nothing about the harness, such as no connection,
propagates; the task then has no result.

This module does NOT decide how a task is solved or graded.
"""

import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from base_harness.errors import ConfigurationError
from base_harness.providers import ProviderSettings
from harness_evals.benchmark_tasks import BenchmarkTask, load_task
from harness_evals.docker import Docker
from harness_evals.evaluation_settings import EvaluationSettings
from harness_evals.grading import grade
from harness_evals.run_records import (
    RESULT_FILE,
    RUN_FILE,
    RunRecord,
    TaskResult,
    read_record,
    results_of,
    write_record,
)
from harness_evals.solving import solve


@dataclass(frozen=True, slots=True)
class SuiteRun:
    """Everything a run needs."""

    benchmark_folder: Path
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

        return [load_task(self.benchmark_folder, identifier) for identifier in identifiers]


async def run_suite(run: SuiteRun) -> tuple[TaskResult, ...]:
    """Run the tasks that have no result yet, and return all results."""
    task_limit = run.record.settings.turn_budget.max_estimated_cost

    if task_limit is None:
        raise ConfigurationError("The settings have no max_estimated_cost for a task.")

    tasks = run.tasks()
    _open_run_folder(run)
    await run.docker.require_running()

    for task in tasks:
        folder = run.folder / task.identifier

        if (folder / RESULT_FILE).is_file():
            continue

        spent = sum(result.estimated_cost for result in results_of(run.folder))

        if spent + task_limit > run.evaluation.suite_cost_limit:
            run.report(f"Stopped: ${spent:.2f} spent, and one more task could pass the limit.")
            break

        # What a stopped attempt left is of no use, and its chat must not go on.
        if folder.exists():
            shutil.rmtree(folder)

        folder.mkdir()
        run.report(f"{task.identifier}: working")
        result = await _run_task(run, task, folder)
        write_record(folder / RESULT_FILE, result)

        outcome = "passed" if result.passed else "failed"
        run.report(f"  {outcome}, {result.ending}, ${result.estimated_cost:.3f}")

    return results_of(run.folder)


async def _run_task(run: SuiteRun, task: BenchmarkTask, folder: Path) -> TaskResult:
    """Solve and grade one task."""
    await run.docker.pull(task.image)
    started_at = time.monotonic()

    solution = await solve(
        task,
        docker=run.docker,
        provider_settings=run.provider_settings,
        settings=run.record.settings,
        minutes=run.evaluation.solve_minutes,
        folder=folder,
    )
    solved_at = time.monotonic()

    passed = await grade(
        task,
        solution.patch,
        docker=run.docker,
        minutes=run.evaluation.grade_minutes,
        folder=folder,
    )

    if not run.keeps_images:
        await run.docker.remove_image(task.image)

    return TaskResult(
        identifier=task.identifier,
        passed=passed,
        ending=solution.ending,
        error=solution.error,
        estimated_cost=solution.estimated_cost,
        model_calls=solution.model_calls,
        context_tokens=solution.context_tokens,
        solve_seconds=solved_at - started_at,
        grade_seconds=time.monotonic() - solved_at,
    )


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


# ---- The benchmark itself ----


async def check_suite(run: SuiteRun) -> bool:
    """Return whether every reference patch passes and every empty one fails."""
    tasks = run.tasks()
    await run.docker.require_running()
    is_sound = True

    for task in tasks:
        folder = run.folder / task.identifier
        folder.mkdir(parents=True, exist_ok=True)
        reference = (task.folder / "solution" / "gold_patch.diff").read_bytes()
        minutes = run.evaluation.grade_minutes

        await run.docker.pull(task.image)
        accepted = await grade(task, reference, docker=run.docker, minutes=minutes, folder=folder)
        empty = await grade(task, b"", docker=run.docker, minutes=minutes, folder=folder)

        if not run.keeps_images:
            await run.docker.remove_image(task.image)

        is_sound = is_sound and accepted and not empty
        run.report(f"{task.identifier}: reference {accepted}, empty {empty}")

    return is_sound
