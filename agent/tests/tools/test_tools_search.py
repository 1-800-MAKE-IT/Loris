"""``search_files``: the same answers in a git folder, a plain one and an ignored one.

Contract under test (``search_files_tool.py``):
- names or matching lines come back, unicode names readable, new files included;
- ``.env`` files never do, and ignored files only when the workspace itself is ignored;
- a pattern cannot leave the workspace, even from a folder inside a repository;
- a bad regular expression is an error with git's reason; nothing found is not an error;
- a command named in the repository's own settings is not run;
- a long line is cut, and too many lines end with a count of the rest.
"""

import subprocess
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from base_harness.tools import BoundTool, NoConfiguration, ToolOutcome
from loris.tools import reading_tool_definitions
from loris.workspace import LocalWorkspace

type ToolCaller = Callable[..., Awaitable[ToolOutcome]]


def fill(folder: Path) -> None:
    """Write the files that every kind of folder is searched for."""
    files = {
        "top.py": "needle 1\n",
        "source/é.py": "x\nneedle 2\n",
        ".env": "needle KEY\n",
        "source/.ENV.local": "needle KEY\n",
        "ignored/log.txt": "needle 3\n",
        ".gitignore": "ignored/\n",
    }
    for name, content in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(content, encoding="utf-8", newline="\n")


def make_repository(folder: Path) -> None:
    subprocess.run(["git", "init", "--quiet", str(folder)], check=True, capture_output=True)


@pytest.mark.parametrize("is_repository", [True, False])
async def test_names_and_lines_are_found(
    call_tool: ToolCaller, tmp_path: Path, is_repository: bool
) -> None:
    fill(tmp_path)
    if is_repository:
        make_repository(tmp_path)

    names = await call_tool("search_files")
    python_names = await call_tool("search_files", file_pattern="**/*.py")
    lines = await call_tool("search_files", text_pattern=r"needle \w+")
    in_folder = await call_tool("search_files", file_pattern="source", text_pattern="needle")

    assert set(names.content.splitlines()) == {".gitignore", "source/é.py", "top.py"}
    assert set(python_names.content.splitlines()) == {"source/é.py", "top.py"}
    assert set(lines.content.splitlines()) == {"source/é.py:2:needle 2", "top.py:1:needle 1"}
    assert in_folder.content == "source/é.py:2:needle 2"


async def test_the_repository_cannot_make_a_search_run_a_command(
    call_tool: ToolCaller, tmp_path: Path
) -> None:
    fill(tmp_path)
    make_repository(tmp_path)
    with (tmp_path / ".git" / "config").open("a", encoding="utf-8") as config:
        config.write('[core]\n\tfsmonitor = "echo ran > ran.txt; false"\n')

    assert "top.py" in (await call_tool("search_files")).content
    assert "top.py" in (await call_tool("search_files", text_pattern="needle")).content
    assert not (tmp_path / "ran.txt").exists()


async def test_a_workspace_that_git_ignores_is_still_searched(tmp_path: Path) -> None:
    fill(tmp_path)
    make_repository(tmp_path)
    workspace = LocalWorkspace(tmp_path / "ignored", hidden_variables=())
    search = BoundTool(reading_tool_definitions(workspace)[1], NoConfiguration())

    assert (await search.invoke({"text_pattern": "needle"}, {})).content == "log.txt:1:needle 3"
    assert (await search.invoke({}, {})).content == "log.txt"


async def test_a_pattern_cannot_leave_the_workspace(tmp_path: Path) -> None:
    fill(tmp_path)
    make_repository(tmp_path)
    workspace = LocalWorkspace(tmp_path / "source", hidden_variables=())
    search = BoundTool(reading_tool_definitions(workspace)[1], NoConfiguration())

    for pattern in ("../**", "a/../../**", r"..\**", f"{tmp_path.as_posix()}/**", "/etc/**"):
        outcome = await search.invoke({"file_pattern": pattern, "text_pattern": "needle"}, {})
        assert outcome.is_error
        assert "must stay inside" in outcome.content


@pytest.mark.skipif(sys.platform != "win32", reason="git follows folder links on Windows only")
@pytest.mark.parametrize("is_repository", [True, False])
async def test_a_folder_link_does_not_lead_out(
    tmp_path: Path, link_folder: Callable[[Path, Path], None], is_repository: bool
) -> None:
    root, outside = tmp_path / "root", tmp_path / "outside"
    fill(root)
    fill(outside)
    if is_repository:
        make_repository(root)
    link_folder(root / "link", outside)
    workspace = LocalWorkspace(root, hidden_variables=())
    search = BoundTool(reading_tool_definitions(workspace)[1], NoConfiguration())

    for arguments in ({}, {"text_pattern": "needle"}, {"file_pattern": "link/**"}):
        assert "link" not in (await search.invoke(arguments, {})).content


async def test_bad_patterns_and_long_results_are_explained(
    call_tool: ToolCaller, tmp_path: Path
) -> None:
    (tmp_path / "wide.txt").write_text("z" * 5_000 + "\n", encoding="utf-8")
    (tmp_path / "long.txt").write_text("many\n" * 5_000, encoding="utf-8")

    invalid = await call_tool("search_files", text_pattern="(")
    nothing = await call_tool("search_files", text_pattern="absent")
    wide = await call_tool("search_files", text_pattern="zzz")
    many = await call_tool("search_files", text_pattern="many")

    assert invalid.is_error
    assert "parenthesis" in invalid.content
    assert not nothing.is_error
    assert nothing.content.startswith("Nothing found.")
    assert wide.content.endswith("zzz [... line cut]")
    assert len(wide.content) < 400
    assert len(many.content) < 16_100
    assert "more lines left out" in many.content


@pytest.mark.parametrize("is_repository", [True, False])
async def test_the_agents_own_notes_are_found_only_when_asked_for(
    call_tool: ToolCaller, tmp_path: Path, is_repository: bool
) -> None:
    if is_repository:
        make_repository(tmp_path)

    note = ".loris/notes/task/STATE.md"
    await call_tool("write_file", path=note, content="needle\n")

    names = await call_tool("search_files", file_pattern=".loris/notes")
    lines = await call_tool("search_files", file_pattern=".loris/notes", text_pattern="needle")
    elsewhere = await call_tool("search_files", text_pattern="needle")

    assert note in names.content.splitlines()
    assert lines.content == f"{note}:1:needle"
    assert note not in elsewhere.content
