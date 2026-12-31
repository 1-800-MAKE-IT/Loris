"""Shared by the terminal tests: a whole chat, with typed keys in and screen text out.

Contract
--------
- ``chat`` -> ``async (server, typed, *, mode="ask") -> str``: opens the harness on
  ``tmp_path / "project"``, starts the interactive chat, types ``typed`` ahead and returns all
  that was shown, without spaces at line ends, once the chat has ended. Each call is a new start
  of the program over the same stored chats. ``typed`` must end with a way to leave.
- ``project``: the folder it works in.

Only the model, the keyboard and the screen are fake; the shipped settings are used.
"""

import io
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

import pytest
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput
from rich.console import Console

from base_harness.testing import FakeModelServer, WireSurface
from loris.application import load_configuration, open_loris
from loris.conversation import ApprovalMode
from loris.terminal.interactive_chat import chat_in_terminal
from loris.terminal.look import UNICODE
from loris.terminal.screen import Screen
from loris.terminal.slash_commands import COMMANDS
from loris.terminal.trace_recorder import TraceRecorder
from loris.terminal.user_input import UserInput
from loris.workspace import LocalWorkspace

type Chat = Callable[..., Coroutine[Any, Any, str]]


@pytest.fixture
def project(tmp_path: Path) -> Path:
    folder = tmp_path / "project"
    folder.mkdir()
    return folder


@pytest.fixture
def chat(tmp_path: Path, project: Path) -> Chat:
    async def run_chat(server: FakeModelServer, typed: str, *, mode: ApprovalMode = "ask") -> str:
        provider_settings, settings = load_configuration("anthropic", None)
        address = server.base_url_for(WireSurface.ANTHROPIC)
        shown, recorder = io.StringIO(), TraceRecorder()

        with create_pipe_input() as keyboard:
            keyboard.send_text(typed)

            async with open_loris(
                settings,
                provider_settings.model_copy(update={"base_url": address, "max_retries": 0}),
                workspace=LocalWorkspace(project, hidden_variables=()),
                data_folder=tmp_path / "home",
                skill_folders=[],
                event_sinks=[recorder],
            ) as harness:
                await chat_in_terminal(
                    harness,
                    screen=Screen(Console(file=shown, width=100), recorder, UNICODE),
                    user_input=UserInput(
                        history_file=tmp_path / "home" / "input_history",
                        command_names=list(COMMANDS),
                        input=keyboard,
                        output=DummyOutput(),
                    ),
                    approval_mode=mode,
                )

        return "\n".join(line.rstrip() for line in shown.getvalue().splitlines())

    return run_chat
