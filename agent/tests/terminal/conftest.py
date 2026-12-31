"""Shared by the terminal tests: a whole chat, with typed keys in and screen text out.

Contract
--------
- ``chat`` -> ``async (server, typed, *, mode="ask") -> str``: opens the harness on
  ``tmp_path / "project"``, starts the interactive chat, types ``typed`` ahead and returns all
  that was shown, without spaces at line ends, once the chat has ended. Each call is a new start
  of the program over the same stored chats. Every provider that speaks the Anthropic protocol
  is ``server``. ``typed`` must end with a way to leave.
- ``project``: the folder it works in.

Only the model, the keyboard and the screen are fake; the shipped settings are used.
"""

import io
from collections.abc import Callable, Coroutine
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any

import pytest
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput
from rich.console import Console

from base_harness.testing import FakeModelServer, WireSurface
from loris.application import Loris, load_configuration, open_loris
from loris.conversation import ApprovalMode
from loris.terminal.command_names import COMMANDS
from loris.terminal.interactive_chat import chat_on_providers
from loris.terminal.look import UNICODE
from loris.terminal.screen import Screen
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
        address = server.base_url_for(WireSurface.ANTHROPIC)
        shown, recorder = io.StringIO(), TraceRecorder()

        def open_harness(provider: str) -> AbstractAsyncContextManager[Loris]:
            provider_settings, settings = load_configuration(provider, None)

            if provider_settings.kind == "anthropic_messages":
                changes = {"base_url": address, "max_retries": 0}
                provider_settings = provider_settings.model_copy(update=changes)

            return open_loris(
                settings,
                provider_settings,
                workspace=LocalWorkspace(project, hidden_variables=()),
                data_folder=tmp_path / "home",
                skill_folders=[],
                event_sinks=[recorder],
            )

        with create_pipe_input() as keyboard:
            keyboard.send_text(typed)

            await chat_on_providers(
                "anthropic",
                open_harness,
                screen=Screen(Console(file=shown, width=100), recorder, UNICODE),
                user_input=UserInput(
                    history_file=tmp_path / "input_history",
                    commands=COMMANDS,
                    input=keyboard,
                    output=DummyOutput(),
                ),
                approval_mode=mode,
            )

        return "\n".join(line.rstrip() for line in shown.getvalue().splitlines())

    return run_chat
