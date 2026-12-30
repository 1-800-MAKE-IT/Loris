"""``RestrictedWorkspace``: only files inside the root, never secrets, never a change.

Contract under test (``workspace/restricted_workspace.py``):
- a file inside the root can be read;
- one outside it, and a ``.env`` file, cannot;
- nothing can be written, and no script run.

The real ``LocalWorkspace`` is underneath, and the refused files exist, so a missing check
would let their content through.
"""

from pathlib import Path

import pytest

from base_harness.errors import ToolExecutionError
from coding_harness.workspace import LocalWorkspace, RestrictedWorkspace


async def test_only_plain_files_inside_the_root_can_be_read(tmp_path: Path) -> None:
    root = tmp_path / "project"
    root.mkdir()
    for file_path in (root / "main.py", root / ".env", tmp_path / "outside.txt"):
        file_path.write_text("content", encoding="utf-8")
    workspace = RestrictedWorkspace(LocalWorkspace(root, hidden_variables=()))

    assert await workspace.read_file("main.py") == b"content"
    for path in (".env", "../outside.txt", (tmp_path / "outside.txt").as_posix()):
        with pytest.raises(ToolExecutionError, match="You may not read"):
            await workspace.read_file(path)
    with pytest.raises(ToolExecutionError, match="may not change"):
        await workspace.write_file("main.py", b"")
    with pytest.raises(ToolExecutionError, match="may not run"):
        await workspace.run_script("ls", timeout_seconds=5)
