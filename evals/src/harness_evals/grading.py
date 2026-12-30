"""The second half of a task: the benchmark's own tests judge a patch in a fresh container.

Contract
--------
``async grade(task, patch, *, docker, minutes, folder) -> bool``: whether the task counts as
solved. As in the benchmark's rules, the patch is applied to a new container of the same image, so
nothing else the agent did can touch the tests; then ``tests/test.sh`` runs unchanged, with a
network, and writes 1 or 0 to ``/logs/verifier/reward.txt``.

A patch that cannot be applied, a script that runs out of time, or a missing score is a failure.
Written to ``folder``: ``grader.txt``, and ``tests.txt`` with what the tests themselves printed.

The same function checks the benchmark itself, at no cost: the reference patch must pass and an
empty one must fail (``run --check``).

This module does NOT call any model.
"""

from pathlib import Path
from typing import Final

from harness_evals.benchmark_tasks import BenchmarkTask
from harness_evals.container_workspace import open_repository
from harness_evals.docker import Container, Docker, DockerError

_QUICK_SECONDS: Final = 300

# The benchmark's own three ways to apply a patch, in its order.
_APPLY_PATCH: Final = """
cat > /tmp/replay.patch; cd "$1" || exit 1
git apply --verbose /tmp/replay.patch || git apply --3way /tmp/replay.patch \
  || patch --fuzz=3 -p1 -i /tmp/replay.patch
"""
_RUN_TESTS: Final = "mkdir -p /logs/verifier; bash /tests/test.sh 2>&1 </dev/null"
_REWARD: Final = "/logs/verifier/reward.txt"
_TEST_OUTPUT: Final = (
    "cat /logs/verifier/run-script-stdout.txt /logs/verifier/run-script-stderr.txt"
)


async def grade(
    task: BenchmarkTask, patch: bytes, *, docker: Docker, minutes: float, folder: Path
) -> bool:
    """Return whether ``patch`` solves ``task``."""
    async with docker.container(task, has_network=True) as container:
        root = (await open_repository(container)).root

        # ---- 1. The patch ----
        if patch:
            applied = await container.run(
                ["bash", "-c", _APPLY_PATCH, "apply", root],
                stdin=patch,
                timeout_seconds=_QUICK_SECONDS,
            )

            if applied.exit_code != 0:
                (folder / "grader.txt").write_bytes(applied.output + applied.errors)
                return False

        # ---- 2. The tests ----
        await container.copy_in(task.folder / "tests", "/tests")

        try:
            graded = await container.run(["bash", "-c", _RUN_TESTS], timeout_seconds=minutes * 60)
        except DockerError as error:
            (folder / "grader.txt").write_text(f"{error}\n", encoding="utf-8")
            return False

        (folder / "grader.txt").write_bytes(graded.output)
        (folder / "tests.txt").write_bytes(await _output_of(container, _TEST_OUTPUT))

        # ---- 3. The score ----
        return (await _output_of(container, f"cat {_REWARD}")).strip() == b"1"


async def _output_of(container: Container, command: str) -> bytes:
    """Return what ``command`` prints; nothing when a file is missing."""
    result = await container.run(["bash", "-c", command], timeout_seconds=_QUICK_SECONDS)

    return result.output
