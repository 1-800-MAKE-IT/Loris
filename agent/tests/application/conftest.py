"""Shared by the application tests: the whole program against a fake model server.

Contract
--------
Fixtures:
- ``open_program`` -> ``(server, *, mode="ask", again=False, **settings) -> async context manager
  of ChatSession``. Each call starts the program anew over the same stored chats. ``again`` opens
  the chat it had; ``settings`` replace fields of the shipped ``LorisSettings``.

- ``agents`` -> ``(worker, *, verdicts=..., main=...) -> RoutedPolicy``: the replies of each agent,
  told apart by a phrase of its system prompt. ``main`` hands one brief to the worker unless given.
- ``answer`` -> ``async (session, approved, *, allowed_commands=()) -> ChatUpdate``: gives the same
  answer to every open question, and returns the last update.

The workspace is ``tmp_path / "project"``. Only the model is fake; the shipped settings, prompts
and tools are used.
"""

from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from typing import Any

import pytest

from base_harness.testing import (
    FakeModelServer,
    RoutedPolicy,
    ScriptedPolicy,
    SimulatedReply,
    WireSurface,
    text_reply,
    tool_use_reply,
)
from loris.application import load_configuration, open_loris
from loris.chats import ChatSession, ChatUpdate
from loris.workspace import LocalWorkspace

type Opener = Callable[..., AbstractAsyncContextManager[ChatSession]]


@pytest.fixture
def open_program(tmp_path: Path) -> Opener:
    (tmp_path / "project").mkdir()

    @asynccontextmanager
    async def opened(
        server: FakeModelServer, *, mode: Any = "ask", again: bool = False, **settings: Any
    ) -> AsyncIterator[ChatSession]:
        """Start the program; ``again`` opens the chat it had."""
        provider_settings, shipped = load_configuration("anthropic", None)
        address = server.base_url_for(WireSurface.ANTHROPIC)

        async with open_loris(
            shipped.model_copy(update=settings),
            provider_settings.model_copy(update={"base_url": address, "max_retries": 0}),
            workspace=LocalWorkspace(tmp_path / "project", hidden_variables=()),
            data_folder=tmp_path / "home",
            skill_folders=[],
        ) as harness:
            record = (await harness.chats())[0] if again else None

            async with harness.open_chat(record, harness.chat_options(mode)) as session:
                yield session

    return opened


@pytest.fixture
def agents() -> Callable[..., RoutedPolicy]:
    brief = {"task": "Write one and two.", "context": "ran.txt is new.", "done_when": "Both exist."}

    def scripted(
        worker: Sequence[SimulatedReply],
        *,
        verdicts: Sequence[SimulatedReply] | None = None,
        main: Sequence[SimulatedReply] | None = None,
    ) -> RoutedPolicy:
        """Return a model that answers each agent from its own list."""
        accepted = text_reply('{"approved": true, "feedback": ""}')
        delegates = [tool_use_reply("delegate_to_worker", brief), text_reply("All done.")]

        return RoutedPolicy(
            {
                "You check the finished work of worker": ScriptedPolicy(verdicts or [accepted]),
                "You are the worker": ScriptedPolicy(worker),
                "You are Loris": ScriptedPolicy(main or delegates),
            }
        )

    return scripted


@pytest.fixture
def answer() -> Callable[..., Awaitable[ChatUpdate]]:
    async def answered(
        session: ChatSession, approved: bool, *, allowed_commands: Sequence[str] = ()
    ) -> ChatUpdate:
        """Answer every open question in the same way."""
        requests = (await session.status()).approval_requests
        decision: Any = {"approved": approved, "feedback": ""}
        decisions = {request["question_identifier"]: decision for request in requests}
        updates = session.answer(decisions, allowed_commands=allowed_commands)

        return [update async for update in updates][-1]

    return answered
