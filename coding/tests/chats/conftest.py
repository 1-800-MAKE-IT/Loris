"""Shared by the chat tests: sessions over a real SQLite file, real tools and the real SDK.

Contract
--------
Fixture:
- ``open_session`` -> ``(server, record=None, *, mode="ask", **options) -> async context manager
  of ChatSession``. Each call opens the storage anew, as a new process would. ``record`` reopens
  a stored chat. ``options`` are ``compact_at_tokens`` and the caps of ``RunBudgetSettings``.

The workspace is ``tmp_path / "project"`` and the chats are in ``tmp_path / "home"``. Only the
model is fake.
"""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from typing import Any

import pytest

from base_harness.config import validate_settings
from base_harness.models import ModelClient, ModelSettings
from base_harness.observability import EventDispatcher
from base_harness.providers import ProviderSettingsDocument, build_model_provider
from base_harness.runtime import RunBudgetSettings, RunSettings
from base_harness.testing import FakeModelServer, WireSurface
from coding_harness.chats import (
    ChatRecord,
    ChatSession,
    TurnLimits,
    new_chat_record,
    open_chat_storage,
)
from coding_harness.conversation import ApprovalMode, ChatDependencies
from coding_harness.tools import coding_tools
from coding_harness.workspace import LocalWorkspace

PRICE = {
    "input_per_million": 1.0,
    "output_per_million": 10.0,
    "cache_read_per_million": 0.1,
    "cache_write_per_million": 2.0,
}


@pytest.fixture
def open_session(tmp_path: Path) -> Callable[..., AbstractAsyncContextManager[ChatSession]]:
    project = tmp_path / "project"
    project.mkdir()

    @asynccontextmanager
    async def opened(
        server: FakeModelServer,
        record: ChatRecord | None = None,
        *,
        mode: ApprovalMode = "ask",
        compact_at_tokens: int = 75_000,
        **caps: Any,
    ) -> AsyncIterator[ChatSession]:
        provider = {
            "kind": "anthropic_messages",
            "name": "anthropic",
            "api_key_environment_variable": "ANTHROPIC_API_KEY",
            "base_url": server.base_url_for(WireSurface.ANTHROPIC),
            "max_retries": 0,
            "models": [
                {
                    "model_identifier": "test-model",
                    "wire_name": "test-model",
                    "reasoning": True,
                    "effort_levels": [],
                    "price": PRICE,
                }
            ],
        }
        settings = validate_settings({"provider": provider}, ProviderSettingsDocument).provider
        workspace = LocalWorkspace(project, hidden_variables=())
        events = EventDispatcher([], max_preview_characters=200)
        tools = coding_tools(workspace, web_search_key=None)

        async with (
            build_model_provider(settings) as model_provider,
            open_chat_storage(tmp_path / "home") as storage,
        ):
            dependencies = ChatDependencies(
                model_client=ModelClient(model_provider, events),
                model_settings=ModelSettings(model_identifier="test-model"),
                tools={tool.name: tool for tool in tools},
                workspace=workspace,
                events=events,
                compaction_request="Summarise.",
                compact_at_tokens=compact_at_tokens,
            )
            chat = record or new_chat_record(
                workspace=workspace.root,
                provider_name="anthropic",
                model_identifier="test-model",
            )
            yield ChatSession(
                chat,
                storage=storage,
                dependencies=dependencies,
                system_prompt="prompt" if record is None else "another prompt",
                limits=TurnLimits(RunSettings(), RunBudgetSettings(**caps)),
                approval_mode=mode,
            )

    return opened
