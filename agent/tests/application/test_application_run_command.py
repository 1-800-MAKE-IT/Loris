"""The ``run`` command as a user starts it, against the fake server.

Contract under test (``cli.py``, ``application/``, ``terminal/one_shot.py``):
- the whole program works in a real process: a tool runs, the explorer answers and is checked,
  the reply goes to standard output and progress to standard error;
- the explorer uses its own model and gets no tool that changes anything;
- a call that needs approval is refused, and the run goes on;
- no command sees the key;
- an error is a message and a hint with exit code 1, never a stack trace.

Each test starts ``python -m loris`` in a temporary project. The provider file is the
shipped one with only its address changed.
"""

import json
import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest

import loris
from base_harness.testing import (
    FakeModelServer,
    ScriptedPolicy,
    WireSurface,
    emit_output_reply,
    multi_tool_use_reply,
    text_reply,
    tool_use_reply,
)

CONFIGS = Path(loris.__file__).parent / "configs"
BRIEF = {"task": "Where is x?", "context": "We rename it.", "done_when": "Every place is listed."}


@pytest.fixture
def project(tmp_path: Path) -> Path:
    folder = tmp_path / "project"
    folder.mkdir()
    (folder / "AGENTS.md").write_text("Use tabs.", encoding="utf-8")
    return folder


def run_command(
    project: Path, address: str, *arguments: str, variables: Mapping[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    provider_text = (CONFIGS / "providers" / "anthropic.yaml").read_text(encoding="utf-8")
    provider_file = project.parent / "provider.yaml"
    provider_file.write_text(
        provider_text.replace("https://api.anthropic.com", address), encoding="utf-8"
    )
    settings_file = CONFIGS / "settings" / "anthropic.yaml"
    options = ["--provider", str(provider_file), "--settings", str(settings_file)]
    home = {"LORIS_HOME": str(project.parent / "home")}

    return subprocess.run(
        [sys.executable, "-m", "loris", "run", *arguments, *options],
        cwd=project,
        env={**os.environ, **home, **(variables or {})},
        capture_output=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )


def test_a_task_is_done_from_start_to_finish(project: Path) -> None:
    show_key = "echo key=[$ANTHROPIC_API_KEY] > made.txt"
    calls = [("bash", {"command": show_key}), ("delegate_to_explorer", BRIEF)]
    replies = [
        multi_tool_use_reply(calls),
        emit_output_reply(
            {"answer": "In a.py.", "relevant_files": ["a.py"], "worklog": "Searched."}
        ),
        text_reply('{"approved": true, "feedback": ""}'),
        text_reply("Done é."),
    ]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        address = server.base_url_for(WireSurface.ANTHROPIC)
        done = run_command(project, address, "do it", "--mode", "auto", "--json")

    server.journal.assert_no_failures()
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout)
    assert (result["reply"], result["model_calls"]) == ("Done é.", 4)
    assert done.stderr.splitlines()[0].startswith("bash  echo key=")
    assert (project / "made.txt").read_text(encoding="utf-8") == "key=[]\n"

    first, explorer, gate, last = server.journal.requests
    assert "Use tabs." in first.system_text
    assert first.body["model"] == "claude-sonnet-5-6"
    assert explorer.body["model"] == "claude-haiku-5-5"
    tools = explorer.body["tools"]
    assert isinstance(tools, list)
    assert [tool["name"] for tool in tools] == ["read_file", "search_files", "emit_output"]
    assert "Every place is listed." in gate.last_user_text
    assert "In a.py." in str(last.messages[-1])


def test_a_call_that_needs_approval_is_refused(project: Path) -> None:
    replies = [tool_use_reply("bash", {"command": "echo 1 > made.txt"}), text_reply("I could not.")]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        done = run_command(project, server.base_url_for(WireSurface.ANTHROPIC), "do it")

    assert (done.returncode, done.stdout) == (0, "I could not.\n")
    assert "failed: bash  echo 1 > made.txt: " in done.stderr
    assert "Nobody can approve" in str(server.journal.requests[1].messages)
    assert not (project / "made.txt").exists()


@pytest.mark.parametrize(
    ("arguments", "variables", "message"),
    [
        (["do it"], {"ANTHROPIC_API_KEY": ""}, "ANTHROPIC_API_KEY"),
        (["do it"], {}, "connection"),
    ],
)
def test_an_error_is_shown_without_a_stack_trace(
    project: Path, arguments: list[str], variables: dict[str, str], message: str
) -> None:
    done = run_command(project, "http://127.0.0.1:9", *arguments, variables=variables)

    assert done.returncode == 1
    assert done.stderr.startswith("Error: ")
    assert "Hint: " in done.stderr
    assert "Traceback" not in done.stderr
    assert message.lower() in done.stderr.lower()
