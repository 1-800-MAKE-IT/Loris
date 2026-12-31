"""The second half of a task: the benchmark's own tests judge a patch in a fresh container.

Contract
--------
- ``async prepare_judge(docker)``: builds the image of ``judge/``, once before any grading.
- ``async grade(task, patch, *, docker, minutes, folder) -> bool``: whether the patch solves the
  task. As in the benchmark's rules, it is applied to a new container of the task's image, so
  nothing else the agent did can touch the tests; then the task's own script runs, with a network,
  and the official code reads what it printed.

A patch that does not apply, and tests that run out of time or memory, are failures. Written to
``folder``: ``grader.txt``, with how the patch was applied and the official report, and
``tests.txt`` with what the tests printed.

Errors: ``DockerError`` when the container ended early, the script did not reach its end, or the
judge gave no report or blames the machine. None of that says anything about the solution, and
grading is free, so it can be done again.

This module does NOT call any model.
"""

import json
import time
from hashlib import sha256
from pathlib import Path
from typing import Final

from harness_evals.benchmark_tasks import BenchmarkTask
from harness_evals.container_workspace import open_repository
from harness_evals.docker import CommandResult, Container, Docker, DockerError

_JUDGE_FOLDER: Final = Path(__file__).parent / "judge"

_QUICK_SECONDS: Final = 300
_OUT_OF_TIME: Final = (124, 137)
_END_OF_TESTS: Final = ">>>>> End Test Output"
_EXIT_CODE: Final = ">>>>> Test Exit Code"

# An empty patch is no error here, as it is for git.
_APPLY_PATCH: Final = """
cat > /tmp/model.patch; cd "$1" || exit 1
[ ! -s /tmp/model.patch ] || git apply --verbose /tmp/model.patch 2>&1
"""
_RUN_TESTS: Final = """
cat > /tmp/eval.sh
timeout -k 10 "$1" bash /tmp/eval.sh 2>&1 </dev/null
"""


async def prepare_judge(docker: Docker) -> None:
    """Build the image that reads test logs, unless it is there."""
    if not await docker.has_image(_judge_image()):
        await docker.build(_JUDGE_FOLDER, _judge_image())


def _judge_image() -> str:
    """Return the image's name, which changes with its files."""
    files = sorted(path for path in _JUDGE_FOLDER.iterdir() if path.is_file())
    content = b"".join(path.read_bytes() for path in files)

    return f"harness-evals-judge:{sha256(content).hexdigest()[:12]}"


async def grade(
    task: BenchmarkTask, patch: bytes, *, docker: Docker, minutes: float, folder: Path
) -> bool:
    """Return whether ``patch`` solves ``task``."""
    seconds = minutes * 60

    async with docker.container(task.image, has_network=True) as container:
        # ---- 1. The patch ----
        applied = await _apply(container, patch)
        (folder / "grader.txt").write_bytes(applied.output + applied.errors)

        if applied.exit_code != 0:
            await container.require_running()
            return False

        # ---- 2. The tests ----
        started_at = time.monotonic()
        tested = await container.run(
            ["bash", "-c", _RUN_TESTS, "grade", f"{seconds:g}"],
            stdin=_test_script(task).encode("utf-8"),
            timeout_seconds=seconds + _QUICK_SECONDS,
        )
        took = time.monotonic() - started_at

    log = tested.output.decode("utf-8", "replace")
    (folder / "tests.txt").write_bytes(tested.output + tested.errors)

    # A container that is killed gives the same exit code, but earlier.
    if tested.exit_code in _OUT_OF_TIME and took >= seconds:
        return False

    if _END_OF_TESTS not in log:
        raise _no_score(task, folder / "tests.txt")

    # ---- 3. The score ----
    request = {"task": task.model_dump(mode="json"), "log": log}
    judged = await docker.run(
        ["run", "--rm", "--interactive", "--network", "none", _judge_image()],
        stdin=json.dumps(request).encode("utf-8"),
        timeout_seconds=_QUICK_SECONDS,
    )
    (folder / "grader.txt").write_bytes(applied.output + judged.errors + judged.output)

    if judged.exit_code != 0:
        raise _no_score(task, folder / "grader.txt")

    report = json.loads(judged.output.splitlines()[-1])

    # A solution can use up the memory every time, so that is its own fault.
    if report["infra_failure"] and report["infra_failure_reason"] != "out_of_memory":
        raise _no_score(task, folder / "grader.txt")

    return report["resolved"] is True


async def _apply(container: Container, patch: bytes) -> CommandResult:
    """Apply ``patch`` to the repository."""
    root = (await open_repository(container)).root

    return await container.run(
        ["bash", "-c", _APPLY_PATCH, "apply", root], stdin=patch, timeout_seconds=_QUICK_SECONDS
    )


def _test_script(task: BenchmarkTask) -> str:
    """Return the task's script, which then also prints the exit code of the tests.

    The official runner adds these two lines too. With them the judge notices tests that crashed
    after some had passed.
    """
    lines: list[str] = []

    for line in task.eval_script.splitlines():
        if _END_OF_TESTS in line:
            lines += ["tests_exit_code=$?", line, f'echo "{_EXIT_CODE}: $tests_exit_code"']
        else:
            lines.append(line)

    return "\n".join(lines) + "\n"


def _no_score(task: BenchmarkTask, log: Path) -> DockerError:
    """Return the error for a grading that did not work."""
    return DockerError(
        f"Grading {task.identifier} gave no score.",
        hint=f"See {log}. The same command grades it again, for free.",
    )
