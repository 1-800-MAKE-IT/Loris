"""The harness's tools inside a container behave as they do on this machine.

Contract under test (``container_workspace.py``, ``docker.py``, ``benchmark_tasks.py``):
- a script runs exactly as written, from the repository, and its exit code comes back;
- time and output limits stop a program; what runs in the background does not hold it up;
- files are read and written as bytes, and a failure is an error the model can act on;
- a container gets no network when told so, its limits, and nothing of our environment;
- changed or missing tasks are refused.
"""

import time
from collections.abc import Callable
from pathlib import Path

import pytest

from base_harness.errors import ConfigurationError, ToolExecutionError
from harness_evals import container_workspace
from harness_evals.benchmark_tasks import load_tasks
from harness_evals.container_workspace import open_repository
from harness_evals.docker import Docker


async def test_programs_and_files(
    benchmark: Path, docker: Docker, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(container_workspace, "_MAXIMUM_OUTPUT_BYTES", 1_000)

    async with docker.container("registry/image:tag", has_network=False) as container:
        workspace = await open_repository(container)

        # ---- Programs ----
        written = "printf '%s\\n' 'a\\tb \"c\" é'; cat answer.txt; echo last >&2; exit 124"
        result = await workspace.run_script(written, timeout_seconds=20)
        assert (result.output, result.exit_code) == ('a\\tb "c" é\nbroken\nlast\n', 124)

        started_at = time.monotonic()
        result = await workspace.run_script("sleep 30 & echo now", timeout_seconds=20)
        assert (result.output, result.ending) == ("now\n", "finished")
        result = await workspace.run_script("echo before; sleep 30", timeout_seconds=2)
        assert (result.output, result.ending) == ("before\n", "timed_out")
        result = await workspace.run_script("yes; echo end", timeout_seconds=20)
        assert result.ending == "too_much_output"
        assert len(result.output) <= 1_001
        assert time.monotonic() - started_at < 20

        # ---- Files ----
        await workspace.write_file("new folder/a.bin", b"\x00\r\n\xff")
        assert await workspace.read_file("new folder/a.bin") == b"\x00\r\n\xff"
        with pytest.raises(ToolExecutionError, match="No such file"):
            await workspace.read_file("missing.txt")
        with pytest.raises(ToolExecutionError, match="it is a folder"):
            await workspace.read_file("new folder")

        # ---- Paths ----
        assert workspace.resolve("a/../b.py").path == f"{workspace.root}/b.py"
        assert not workspace.resolve("../b.py").is_inside


async def test_a_container_is_closed_off_and_removed(
    benchmark: Path, docker: Docker, docker_log: Callable[[], list[list[str]]]
) -> None:
    with pytest.raises(ZeroDivisionError):
        async with docker.container("registry/image:tag", has_network=False):
            raise ZeroDivisionError

    run, remove = docker_log()
    assert run[run.index("--network") + 1] == "none"
    assert run[run.index("--cpus") + 1 : run.index("--cpus") + 4] == ["1", "--memory", "4096m"]
    assert not any("KEY=" in argument for argument in run)
    assert remove[:2] == ["rm", "--force"]


def test_changed_and_missing_tasks_are_refused(benchmark: Path, benchmark_sha256: str) -> None:
    [task] = load_tasks(benchmark, ["two"], benchmark_sha256)
    assert "Fix the answer." in task.instruction

    with pytest.raises(ConfigurationError, match="has no three"):
        load_tasks(benchmark, ["one", "three"], benchmark_sha256)

    benchmark.write_text("[]")
    with pytest.raises(ConfigurationError, match="not the tasks"):
        load_tasks(benchmark, ["one"], benchmark_sha256)
