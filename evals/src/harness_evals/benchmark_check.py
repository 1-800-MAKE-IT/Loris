"""Checks the benchmark itself, on this machine, before anything is paid for.

Contract
--------
``async check_suite(run) -> bool``: grades each task's reference patch, which must pass, and an
empty one, which must fail, and reports both. ``True`` when every task behaves. If one does not,
its score would say nothing about the harness.

No model is called. What the graders print goes to ``<run folder>/check/<task>``, apart from the
results of a run with the same label.

This module does NOT solve tasks (``suite_run.py`` does).
"""

from harness_evals.benchmark_tasks import short_name
from harness_evals.grading import grade, prepare_judge
from harness_evals.suite_run import SuiteRun


async def check_suite(run: SuiteRun) -> bool:
    """Return whether every reference patch passes and every empty one fails."""
    tasks = run.tasks()
    await run.docker.require_running()
    await prepare_judge(run.docker)
    is_sound = True

    for task in tasks:
        folder = run.folder / "check" / short_name(task.identifier)
        folder.mkdir(parents=True, exist_ok=True)
        reference = task.patch.encode("utf-8")
        minutes = run.evaluation.grade_minutes

        await run.docker.pull(task.image)
        accepted = await grade(task, reference, docker=run.docker, minutes=minutes, folder=folder)
        empty = await grade(task, b"", docker=run.docker, minutes=minutes, folder=folder)

        if not run.keeps_images:
            await run.docker.remove_image(task.image)

        is_sound = is_sound and accepted and not empty
        run.report(f"{folder.name}: reference {accepted}, empty {empty}")

    return is_sound
