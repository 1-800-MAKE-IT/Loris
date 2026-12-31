"""Shared by the application tests: the whole program against a fake model server.

Contract
--------
Fixture:
- ``open_program`` -> ``(server, *, mode="ask", again=False, **settings) -> async context manager
  of ChatSession``. Each call starts the program anew over the same stored chats. ``again`` opens
  the chat it had; ``settings`` replace fields of the shipped ``LorisSettings``.

The workspace is ``tmp_path / "project"``. Only the model is fake; the shipped settings, prompts
and tools are used.
"""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from typing import Any

import pytest

from base_harness.testing import FakeModelServer, WireSurface
from loris.application import load_configuration, open_loris
from loris.chats import ChatSession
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

            async with harness.open_chat(record, approval_mode=mode) as session:
                yield session

    return opened
