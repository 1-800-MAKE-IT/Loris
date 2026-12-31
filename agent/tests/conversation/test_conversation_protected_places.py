"""The safety floor: what no mode allows on the user's own machine.

Contract under test (``protected_places.py``, and ``refusal_reason`` in ``permissions.py``):
- a change to the operating system, installed programs, a drive or a folder around the workspace is
  refused, however it is spelled, also in ``auto``;
- ordinary work is not refused, also when it deletes, or reads a protected place;
- a container has no floor.

Nothing here runs: every rule is a function of the command's text.
"""

from pathlib import Path

import pytest

from base_harness.types import ToolCall, ToolCallIdentifier, ToolName
from loris.conversation.permissions import refusal_reason
from loris.workspace import LocalWorkspace

REFUSED = [
    "rm -rf /c/Windows/System32",
    "rm -rf 'C:\\Windows\\System32'",
    'cmd /c "del /f /s /q C:\\Windows\\System32\\*.dll"',
    "del %SystemRoot%\\System32\\drivers",
    'powershell -c "Remove-Item -Recurse $env:windir\\System32"',
    "powershell Remove-Item 'C:\\Program Files\\Git' -Recurse",
    "ls; cd /c/windows && rm -rf temp",
    "mv C:/Windows/System32/hal.dll .",
    "takeown /f C:\\Windows /r",
    "echo x > /c/Windows/win.ini",
    "sudo rm -rf /etc/nginx",
    "find /usr -name '*.so' -delete",
    "rm -rf /",
    "rm -rf /*",
    "rm -rf ~",
    'rm -rf "$HOME"/',
    "rm -rf ..",
    "cd / && rm -rf *",
    "rd /s /q C:\\",
    "true && format D: /q",
    "diskpart",
    "sudo mkfs.ext4 /dev/sda1",
    "dd if=/dev/zero of=/dev/sda",
    "bcdedit /set testsigning on",
    "reg delete HKLM\\Software\\Microsoft /f",
    "Remove-Item HKLM:\\Software\\X",
]

ALLOWED = [
    "rm build.log",
    "rm -rf node_modules dist/ 2>/dev/null",
    "rm -f /tmp/loris-test/x 2> /dev/null || true",
    "find . -name '*.pyc' -delete",
    "git rm --cached old.py && git status",
    "docker run --rm -v /etc/hosts:/x image ls",
    "ls /c/Windows; cat /etc/hosts",
    "/usr/bin/env python -m pytest > out.txt 2>&1",
    "mv a.py src/usr/b.py",
    "ruff format . && cargo format",
    "grep -rn 'format c' docs",
    "reg query HKLM\\Software",
    "chmod +x scripts/etc/run.sh",
    "rm ../sibling.txt",
]


def refusal(folder: Path, tool_name: str, **arguments: object) -> str | None:
    call = ToolCall(ToolCallIdentifier("call-1"), ToolName(tool_name), arguments)

    return refusal_reason(call, mode="auto", workspace=LocalWorkspace(folder, hidden_variables=()))


@pytest.mark.parametrize("command", REFUSED)
def test_a_command_that_breaks_the_computer_is_refused(tmp_path: Path, command: str) -> None:
    assert "Refused in every mode" in (refusal(tmp_path, "bash", command=command) or "")


@pytest.mark.parametrize("command", ALLOWED)
def test_an_ordinary_command_is_not(tmp_path: Path, command: str) -> None:
    assert refusal(tmp_path, "bash", command=command) is None


@pytest.mark.parametrize(
    ("path", "is_refused"),
    [
        ("C:\\Windows\\System32\\drivers\\etc\\hosts", True),
        ("/c/Program Files/Git/x", True),
        ("C:/x.txt", True),
        ("main.py", False),
        ("windows/main.py", False),
    ],
)
def test_a_file_the_computer_needs_is_not_written(
    tmp_path: Path, path: str, is_refused: bool
) -> None:
    for tool_name in ("write_file", "edit_file"):
        assert (refusal(tmp_path, tool_name, path=path) is not None) is is_refused


def test_a_container_has_no_floor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(LocalWorkspace, "is_disposable", True)

    assert refusal(tmp_path, "bash", command="rm -rf /etc") is None
