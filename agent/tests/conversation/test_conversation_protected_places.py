"""The safety floor: what no mode allows on the user's own machine.

Contract under test (``protected_places.py``, ``command_targets.py``, ``system_commands.py``,
``known_programs.py``, ``shell_commands.py``, ``shell_words.py``, ``folder_track.py``,
and ``refusal_reason`` in ``permissions.py``):
- a change to the operating system, installed programs, a drive or a folder around the workspace is
  refused, however it is spelled, also in ``auto``;
- ordinary work is not refused, also when it deletes, or reads a protected place;
- a container has no floor.

Nothing here runs: every rule is a function of the command's text.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from base_harness.types import ToolCall, ToolCallIdentifier, ToolName
from loris.conversation.permissions import refusal_reason
from loris.conversation.protected_places import change_refusal, command_refusal
from loris.workspace import LocalWorkspace


def commands_of(name: str) -> list[str]:
    lines = Path(__file__).with_name(f"commands_{name}.txt").read_text(encoding="utf-8")
    return [line for line in lines.splitlines() if not line.startswith("#")]


# A line of its own ends each of them, which a list of lines cannot show.
HERE_DOCUMENTS = [
    "cat > Dockerfile <<'EOF'\nFROM alpine\nRUN chmod +x /usr/local/bin/entry.sh\nEOF",
    "git commit -m \"$(cat <<'EOF'\nFix paths\n\n- Move the socket out of /usr/run\nEOF\n)\"",
]


def refusal(folder: Path, tool_name: str, **arguments: object) -> str | None:
    call = ToolCall(ToolCallIdentifier("call-1"), ToolName(tool_name), arguments)

    return refusal_reason(call, mode="auto", workspace=LocalWorkspace(folder, hidden_variables=()))


@pytest.mark.parametrize("command", [*commands_of("refused"), "rm -rf \\\n  /c/Windows/Temp"])
def test_a_command_that_breaks_the_computer_is_refused(tmp_path: Path, command: str) -> None:
    assert "Refused in every mode" in (refusal(tmp_path, "bash", command=command) or "")


@pytest.mark.parametrize("command", [*commands_of("allowed"), *HERE_DOCUMENTS])
def test_an_ordinary_command_is_not(tmp_path: Path, command: str) -> None:
    assert refusal(tmp_path, "bash", command=command) is None


@pytest.mark.parametrize(
    ("path", "is_refused"),
    [
        ("C:\\Windows\\System32\\drivers\\etc\\hosts", True),
        ("/c/Program Files/Git/x", True),
        ("C:/x.txt", False),
        ("\\\\?\\C:\\Windows\\x", True),
        ("\\\\localhost\\c$\\Windows\\x", True),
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


def test_folders_around_the_workspace_are_kept(tmp_path: Path) -> None:
    project = tmp_path / "John Smith" / "project"
    project.mkdir(parents=True)

    for command in (f'rm -rf "{project.parent}"', "rm -rf x/../..", f"cd '{tmp_path}'; rm -rf *"):
        assert refusal(project, "bash", command=command), command

    assert refusal(project, "bash", command=f'cd "{project.parent}" && rm -rf old') is None


@dataclass(frozen=True)
class NamedFolder:
    """A workspace of which only the name matters."""

    root: str


@pytest.mark.parametrize("root", ["D:/project", "/app", "/usr/src/app"])
def test_everything_in_the_workspace_is_free_wherever_it_is(root: str) -> None:
    workspace: Any = NamedFolder(root)

    for command in ("cp ../x.txt .", "rm -f *", "git clean -fd", "chmod -R u+w .", "rm x"):
        assert command_refusal(command, workspace=workspace) is None, command

    assert change_refusal(f"{root}/a.py", workspace=workspace) is None
    assert command_refusal("rm -rf ..", workspace=workspace)


def test_the_home_folder_as_workspace_keeps_what_is_personal() -> None:
    workspace: Any = NamedFolder(str(Path.home()))

    for command in ("rm -rf *", "rm -rf Documents", "cd Downloads && rm -rf *"):
        assert command_refusal(command, workspace=workspace), command

    assert command_refusal("rm -rf scratch", workspace=workspace) is None
