"""The file tools: pages, exact edits, and files that keep their form.

Contract under test (``read_file_tool.py``, ``edit_file_tool.py``, ``write_file_tool.py``):
- a page holds whole lines, under a header with the true range; a huge line is cut;
- an edit needs text that occurs once, or ``replace_all``, and says why it failed;
- a Windows file stays one, its byte-order mark included, whichever tool changes it;
- text is inserted as it is, backslashes included;
- a binary file, a folder and a missing file give an error the model can act on.
"""

import subprocess
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from base_harness.tools import ToolOutcome

type ToolCaller = Callable[..., Awaitable[ToolOutcome]]


# ---- read_file ----


async def test_a_page_has_whole_lines_and_the_true_range(
    call_tool: ToolCaller, tmp_path: Path
) -> None:
    (tmp_path / "small.txt").write_bytes(b"\xef\xbb\xbfone\r\ntwo\r\nthree\r\n")
    (tmp_path / "wide.txt").write_text("\n".join(["x" * 999] * 100), encoding="utf-8")

    assert (await call_tool("read_file", path="small.txt")).content == (
        "lines 1-3 of 3\none\ntwo\nthree"
    )
    page = await call_tool("read_file", path="small.txt", first_line=2, line_count=1)
    assert page.content == "lines 2-2 of 3\ntwo"
    wide = await call_tool("read_file", path="wide.txt", first_line=5)
    assert wide.content.startswith("lines 5-20 of 100\n")
    assert len(wide.content.splitlines()) == 17


async def test_an_odd_file_is_explained(call_tool: ToolCaller, tmp_path: Path) -> None:
    (tmp_path / "huge.txt").write_text("y" * 50_000, encoding="utf-8")
    (tmp_path / "empty.txt").touch()
    (tmp_path / "binary").write_bytes(b"a\0b")
    (tmp_path / "latin").write_bytes(b"caf\xe9")

    huge = await call_tool("read_file", path="huge.txt")
    assert huge.content.startswith("line 1 of 1, only its first 16000 of 50000 characters\nyyy")
    assert (await call_tool("read_file", path="empty.txt")).content == "(empty file)"
    for path, reason in {
        "binary": "not UTF-8 text",
        "latin": "not UTF-8 text",
        "missing": "could not be read",
        ".": "is a folder",
    }.items():
        outcome = await call_tool("read_file", path=path)
        assert outcome.is_error
        assert reason in outcome.content
    past_the_end = await call_tool("read_file", path="huge.txt", first_line=9)
    assert past_the_end.is_error
    assert past_the_end.content.startswith("huge.txt has only 1 lines.")


# ---- edit_file ----


async def test_an_edit_replaces_only_text_that_occurs_once(
    call_tool: ToolCaller, tmp_path: Path
) -> None:
    file = tmp_path / "code.py"
    file.write_bytes(b"a = 1\nb = 1\n")

    (tmp_path / "overlap").write_bytes(b"aaa")
    overlap = await call_tool("edit_file", path="overlap", old_text="aa", new_text="b")
    assert "occurs 2 times" in overlap.content

    twice = await call_tool("edit_file", path="code.py", old_text="= 1", new_text="= 2")
    missing = await call_tool("edit_file", path="code.py", old_text="c = 1", new_text="")
    same = await call_tool("edit_file", path="code.py", old_text="a = 1", new_text="a = 1")

    assert twice.is_error
    assert "occurs 2 times" in twice.content
    assert missing.is_error
    assert "was not found" in missing.content
    assert same.is_error
    assert "nothing changed" in same.content
    assert file.read_bytes() == b"a = 1\nb = 1\n"

    once = await call_tool("edit_file", path="code.py", old_text="a = 1", new_text=r"a = r'\1\n'")
    every = await call_tool(
        "edit_file", path="code.py", old_text="=", new_text=":=", replace_all=True
    )

    assert (once.is_error, every.content) == (False, "Replaced 2 occurrences in code.py.")
    assert file.read_bytes() == b"a := r'\\1\\n'\nb := 1\n"


async def test_a_windows_file_stays_one(call_tool: ToolCaller, tmp_path: Path) -> None:
    file = tmp_path / "windows.txt"
    file.write_bytes(b"\xef\xbb\xbfone\r\ntwo\r\nthree\r\n")

    await call_tool("edit_file", path="windows.txt", old_text="one\ntwo", new_text="1\n2\n2.5")
    assert file.read_bytes() == b"\xef\xbb\xbf1\r\n2\r\n2.5\r\nthree\r\n"

    await call_tool("write_file", path="windows.txt", content="new\nfile\n")
    assert file.read_bytes() == b"\xef\xbb\xbfnew\r\nfile\r\n"


# ---- write_file ----


@pytest.mark.parametrize("existing", [None, b"old\n", b"\0binary"])
async def test_a_file_is_created_or_replaced(
    call_tool: ToolCaller, tmp_path: Path, existing: bytes | None
) -> None:
    file = tmp_path / "folder" / "file.txt"
    if existing is not None:
        file.parent.mkdir()
        file.write_bytes(existing)

    outcome = await call_tool("write_file", path="folder/file.txt", content="é\n")

    assert outcome == ToolOutcome("Wrote folder/file.txt.", is_error=False)
    assert file.read_bytes() == "é\n".encode()


async def test_git_never_sees_the_agents_notes(call_tool: ToolCaller, tmp_path: Path) -> None:
    subprocess.run(["git", "init", "--quiet", str(tmp_path)], check=True)

    for name in ("STATE.md", "findings.md"):
        await call_tool("write_file", path=f".loris/notes/task/{name}", content="x")

    status = subprocess.run(
        ["git", "-C", str(tmp_path), "status", "--porcelain"], capture_output=True, check=True
    )
    assert (tmp_path / ".loris" / "notes" / "task" / "STATE.md").exists()
    assert status.stdout == b""
