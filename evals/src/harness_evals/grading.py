"""The second half of a task: the benchmark's own tests judge a patch in a fresh container.

Contract
--------
- ``async prepare_judge(docker)``: builds the image of ``judge/``, once before any grading.
- ``async grade(task, patch, *, docker, minutes, folder) -> bool``: whether the patch solves the
  task. As in the benchmark's rules, it is applied to a new container of the task's image, so
  nothing else the agent did can touch the tests; then the task's own script runs, with a network,
  and the official code reads what it printed. The tests run even when the patch could not be
  applied completely: they decide, not this module.

Tests that run out of time are a failure. Written to ``folder``: ``grader.txt``, with how the patch
was applied and the official report, and ``tests.txt`` with what the tests printed.

Errors: ``DockerError`` when the script did not reach its end or the judge gave no report. That says
nothing about the patch, and grading is free, so it can be done again.

This module does NOT call any model.
"""

import json
from pathlib import Path
from typing import Final

from harness_evals.benchmark_tasks import BenchmarkTask
from harness_evals.container_workspace import open_repository
from harness_evals.docker import Container, Docker, DockerError

_JUDGE_FOLDER: Final = Path(__file__).parent / "judge"
_JUDGE_IMAGE: Final = "harness-evals-judge"

_QUICK_SECONDS: Final = 300
_OUT_OF_TIME: Final = (124, 137)
_END_OF_TESTS: Final = b">>>>> End Test Output"

# The benchmark's own ways to apply a patch, in its order.
_APPLY_PATCH: Final = """
cat > /tmp/replay.patch; cd "$1" || exit 1
git apply --verbose /tmp/replay.patch 2>&1 || git apply --verbose --3way /tmp/replay.patch 2>&1 \
  || git apply --verbose --reject /tmp/replay.patch 2>&1 \
  || patch --batch --forward --fuzz=5 -p1 -i /tmp/replay.patch 2>&1
"""
_RUN_TESTS: Final = """
cat > /tmp/eval.sh
timeout -k 10 "$1" bash /tmp/eval.sh 2>&1 </dev/null
"""


async def prepare_judge(docker: Docker) -> None:
    """Build the image that reads test logs, unless it is there."""
    await docker.build(_JUDGE_FOLDER, _JUDGE_IMAGE)


async def grade(
    task: BenchmarkTask, patch: bytes, *, docker: Docker, minutes: float, folder: Path
) -> bool:
    """Return whether ``patch`` solves ``task``."""
    async with docker.container(task.image, has_network=True) as container:
        # ---- 1. The patch ----
        applied = await _apply(container, patch) if patch else b""

        # ---- 2. The tests ----
        seconds = minutes * 60
        tested = await container.run(
            ["bash", "-c", _RUN_TESTS, "grade", f"{seconds:g}"],
            stdin=task.eval_script.encode("utf-8"),
            timeout_seconds=seconds + _QUICK_SECONDS,
        )

    (folder / "tests.txt").write_bytes(tested.output + tested.errors)
    (folder / "grader.txt").write_bytes(applied)

    if tested.exit_code in _OUT_OF_TIME:
        return False

    if _END_OF_TESTS not in tested.output:
        raise _no_score(task, folder / "tests.txt")

    # ---- 3. The score ----
    request = {
        "task": task.model_dump(mode="json"),
        "log": tested.output.decode("utf-8", "replace"),
    }
    judged = await docker.run(
        ["run", "--rm", "--interactive", "--network", "none", _JUDGE_IMAGE],
        stdin=json.dumps(request).encode("utf-8"),
        timeout_seconds=_QUICK_SECONDS,
    )
    (folder / "grader.txt").write_bytes(applied + judged.errors + judged.output)

    if judged.exit_code != 0:
        raise _no_score(task, folder / "grader.txt")

    return json.loads(judged.output.splitlines()[-1])["resolved"] is True


async def _apply(container: Container, patch: bytes) -> bytes:
    """Apply ``patch`` to the repository, and return what was printed."""
    root = (await open_repository(container)).root
    result = await container.run(
        ["bash", "-c", _APPLY_PATCH, "apply", root], stdin=patch, timeout_seconds=_QUICK_SECONDS
    )

    return result.output


def _no_score(task: BenchmarkTask, log: Path) -> DockerError:
    """Return the error for a grading that did not work."""
    return DockerError(
        f"Grading {task.identifier} gave no score.",
        hint=f"See {log}. The same command grades it again, for free.",
    )
