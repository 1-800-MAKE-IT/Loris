"""The second half of a task: the benchmark's own tests judge a patch in a fresh container.

Contract
--------
``async grade(task, patch, *, docker, minutes, folder) -> bool``: whether the task counts as
solved. As in the benchmark's rules, the patch is applied to a new container of the same image, so
nothing else the agent did can touch the tests; then ``tests/test.sh`` runs unchanged, with a
network, and writes 1 or 0 to ``/logs/verifier/reward.txt``. The tests run even when the patch
could not be applied completely: they decide, not this module.

Tests that run out of time are a failure. Written to ``folder``: ``grader.txt``, with how the patch
was applied and what the script printed, and ``tests.txt`` with what the tests themselves printed.

Errors: ``DockerError`` when there is no score. That says nothing about the patch, and grading is
free, so it can be done again.

This module does NOT call any model.
"""

from pathlib import Path
from typing import Final

from harness_evals.benchmark_tasks import BenchmarkTask
from harness_evals.container_workspace import open_repository
from harness_evals.docker import Container, Docker, DockerError

_QUICK_SECONDS: Final = 300
_OUT_OF_TIME: Final = (124, 137)

# The benchmark's own three ways to apply a patch, in its order.
_APPLY_PATCH: Final = """
cat > /tmp/replay.patch; cd "$1" || exit 1
git apply --verbose /tmp/replay.patch 2>&1 || git apply --3way /tmp/replay.patch 2>&1 \
  || patch --fuzz=3 -p1 -i /tmp/replay.patch 2>&1
"""
_RUN_TESTS: Final = """
mkdir -p /logs/verifier
timeout -k 10 "$1" bash /tests/test.sh 2>&1 </dev/null
"""
_REWARD: Final = "cat /logs/verifier/reward.txt"
_TEST_OUTPUT: Final = "cd /logs/verifier && cat run-script-stdout.txt run-script-stderr.txt"


async def grade(
    task: BenchmarkTask, patch: bytes, *, docker: Docker, minutes: float, folder: Path
) -> bool:
    """Return whether ``patch`` solves ``task``."""
    async with docker.container(task, has_network=True) as container:
        root = (await open_repository(container)).root
        applied = b""

        # ---- 1. The patch ----
        if patch:
            applied = await _output_of(container, _APPLY_PATCH, root, stdin=patch)

        # ---- 2. The tests ----
        await container.copy_in(task.folder / "tests", "/tests")
        seconds = minutes * 60
        graded = await container.run(
            ["bash", "-c", _RUN_TESTS, "grade", f"{seconds:g}"],
            timeout_seconds=seconds + _QUICK_SECONDS,
        )
        (folder / "grader.txt").write_bytes(applied + graded.output + graded.errors)
        (folder / "tests.txt").write_bytes(await _output_of(container, _TEST_OUTPUT))

        # ---- 3. The score ----
        score = (await _output_of(container, _REWARD)).strip()

    if score not in (b"0", b"1"):
        if graded.exit_code in _OUT_OF_TIME:
            return False

        raise DockerError(
            f"Grading {task.identifier} gave no score.",
            hint=f"See {folder / 'grader.txt'}. The same command grades it again, for free.",
        )

    return score == b"1"


async def _output_of(
    container: Container, script: str, *arguments: str, stdin: bytes = b""
) -> bytes:
    """Return what ``script`` prints, however it ends."""
    result = await container.run(
        ["bash", "-c", script, "script", *arguments], stdin=stdin, timeout_seconds=_QUICK_SECONDS
    )

    return result.output
