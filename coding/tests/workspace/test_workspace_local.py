"""``LocalWorkspace`` with real processes and files.

Contract under test (``workspace/local_workspace.py``, ``program_runner.py``, ``process_tree.py``):
- a script runs as written, backslashes and length included, and gives its output and exit code;
- it gets no input and none of the hidden variables;
- a timeout and a cancellation kill everything the script started; a timeout keeps the output;
- a process left in the background does not hold the call open; endless output is stopped;
- a program that cannot start, and a file that cannot be read, are errors the model can act on;
- a path is judged after its links are followed.

Every process that must die writes to a file a second later, so its survival would be seen.
"""

import asyncio
import os
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from base_harness.errors import ConfigurationError, ToolExecutionError
from coding_harness.workspace import LocalWorkspace, ProgramResult, program_runner

# Bash's own child, a pipeline and a background process: three ways to outlive a parent.
STUBBORN_SCRIPT = """
echo started
(bash -c 'sleep 2; echo alive > nested') &
(sleep 2; echo alive > pipeline) | cat &
sleep 30
"""


@pytest.fixture
def workspace(tmp_path: Path) -> LocalWorkspace:
    return LocalWorkspace(tmp_path, hidden_variables={"SECRET_API_KEY"})


async def test_a_script_runs_exactly_as_written(workspace: LocalWorkspace) -> None:
    padding = "# " + "x" * 40_000
    script = f"{padding}\nprintf '%s' 'a\\\\b é'\nls missing-file\nexit 3"

    result = await workspace.run_script(script, timeout_seconds=30)

    assert result.output.startswith("a\\\\b é")
    assert "missing-file" in result.output
    assert (result.ending, result.exit_code) == ("finished", 3)


async def test_a_script_gets_no_input_and_no_hidden_variable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SECRET_API_KEY", "canary")
    monkeypatch.setenv("PLAIN_VARIABLE", "kept")
    workspace = LocalWorkspace(tmp_path, hidden_variables={"Secret_Api_Key"})

    script = 'read answer; echo "[$answer] [$SECRET_API_KEY] [$PLAIN_VARIABLE] $GIT_PAGER"'
    result = await workspace.run_script(script, timeout_seconds=30)

    assert result == ProgramResult("[] [] [kept] cat\n", "finished", 0)


async def test_a_timeout_kills_everything_and_keeps_the_output(
    workspace: LocalWorkspace, tmp_path: Path
) -> None:
    result = await workspace.run_script(STUBBORN_SCRIPT, timeout_seconds=1)

    assert result == ProgramResult("started\n", "timed_out", None)
    await asyncio.sleep(2)
    assert list(tmp_path.iterdir()) == []


async def test_a_cancellation_kills_everything(workspace: LocalWorkspace, tmp_path: Path) -> None:
    run = asyncio.create_task(workspace.run_script(STUBBORN_SCRIPT, timeout_seconds=30))
    await asyncio.sleep(1)

    run.cancel()

    with pytest.raises(asyncio.CancelledError):
        await run
    await asyncio.sleep(2)
    assert list(tmp_path.iterdir()) == []


async def test_a_background_process_does_not_hold_the_call_open(workspace: LocalWorkspace) -> None:
    started_at = time.monotonic()

    result = await workspace.run_script("sleep 5 & echo done", timeout_seconds=30)

    assert (result.output, result.exit_code) == ("done\n", 0)
    assert time.monotonic() - started_at < 4


async def test_endless_output_is_stopped(workspace: LocalWorkspace) -> None:
    result = await workspace.run_script("yes", timeout_seconds=60)

    assert (result.ending, result.exit_code) == ("too_much_output", None)


async def test_a_program_that_ends_with_too_much_output_keeps_its_last_words(
    workspace: LocalWorkspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(program_runner, "MAXIMUM_OUTPUT_BYTES", 20)
    monkeypatch.setattr(program_runner, "_CHECK_INTERVAL_SECONDS", 30)

    result = await workspace.run_script("echo first; seq 1000; echo last", timeout_seconds=60)

    assert result == ProgramResult("first\n1\n2\n1000\nlast\n", "finished", 0)


async def test_a_program_that_cannot_start_is_a_tool_error(workspace: LocalWorkspace) -> None:
    with pytest.raises(ToolExecutionError, match="no-such-program could not start"):
        await workspace.run_program(["no-such-program"], timeout_seconds=5)


async def test_files_are_written_with_their_folders_and_read_back(
    workspace: LocalWorkspace, tmp_path: Path
) -> None:
    await workspace.write_file("new/folder/file.txt", b"a\r\n")

    assert await workspace.read_file("new/folder/file.txt") == b"a\r\n"
    with pytest.raises(ToolExecutionError, match=r"missing\.txt could not be read"):
        await workspace.read_file("missing.txt")
    with pytest.raises(ToolExecutionError, match=r"could not be read: .*null"):
        await workspace.read_file("a\0b")
    with pytest.raises(ToolExecutionError, match=r"could not start: .*null"):
        await workspace.run_program(["git", "a\0b"], timeout_seconds=5)
    with pytest.raises(ToolExecutionError, match="new is a folder"):
        await workspace.read_file("new")
    with pytest.raises(ToolExecutionError, match="could not be written"):
        await workspace.write_file("new/folder/file.txt/below", b"")


def test_a_path_is_judged_after_it_is_resolved(workspace: LocalWorkspace, tmp_path: Path) -> None:
    inside = workspace.resolve("source/../main.py")

    assert inside.path == f"{workspace.root}/main.py"
    assert (inside.is_inside, inside.is_secret) == (True, False)
    assert not workspace.resolve("../other.py").is_inside
    assert workspace.resolve("folder/.ENV.local").is_secret
    assert not workspace.resolve(".env.example").is_secret


@pytest.mark.skipif(os.name != "nt", reason="Git Bash paths exist on Windows only")
async def test_a_git_bash_path_means_the_same_file_to_a_script(workspace: LocalWorkspace) -> None:
    drive, rest = workspace.root.split(":")

    assert workspace.resolve(f"/{drive.lower()}{rest}/main.py").is_inside

    printed = await workspace.run_script("cygpath -m -l /tmp", timeout_seconds=30)
    assert workspace.resolve("/tmp").path == printed.output.strip()


def test_a_path_through_a_link_is_judged_by_where_it_leads(
    tmp_path: Path, link_folder: Callable[[Path, Path], None]
) -> None:
    root, outside = tmp_path / "root", tmp_path / "outside"
    root.mkdir()
    outside.mkdir()
    link_folder(root / "link", outside)

    resolved = LocalWorkspace(root, hidden_variables=()).resolve("link/file.txt")

    assert (resolved.path, resolved.is_inside) == (f"{outside.as_posix()}/file.txt", False)


def test_a_workspace_must_be_a_folder(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="is not a folder"):
        LocalWorkspace(tmp_path / "missing", hidden_variables=())
