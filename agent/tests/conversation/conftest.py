"""Shared by the conversation tests: a chat over the real tools, files and SDK.

Contract
--------
Fixtures:
- ``open_chat`` -> ``(server, **settings) -> async context manager of OpenChat``: a chat graph
  whose model is the fake server, whose workspace is ``tmp_path`` and whose saver is in memory.
  ``settings`` replaces fields of ``ModelSettings``; ``compact_at_tokens`` is 75,000.
- ``OpenChat``: ``graph``; ``config(mode="ask", *, decisions=None, **budget)``, a new turn's
  config with its own budget; and ``run(value, config)``, which runs the graph and returns
  ``(state, progress)``.

Only the model is fake: each reply still crosses HTTP and the real SDK. The model has prices, so
costs are real sums.
"""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver

from base_harness.config import validate_settings
from base_harness.models import ModelClient, ModelSettings
from base_harness.observability import EventDispatcher
from base_harness.providers import ProviderSettingsDocument, build_model_provider
from base_harness.runtime import RunBudgetSettings, RunSettings, build_root_runnable_config
from base_harness.testing import FakeModelServer, WireSurface
from base_harness.types import ThreadId
from loris.conversation import (
    ChatDependencies,
    ChatGraph,
    ChatState,
    RunPermissions,
    build_chat_graph,
    with_permissions,
)
from loris.tools import coding_tools
from loris.workspace import LocalWorkspace

MODEL = {
    "model_identifier": "test-model",
    "wire_name": "test-model",
    "reasoning": True,
    "effort_levels": [],
    "price": {
        "input_per_million": 1.0,
        "output_per_million": 10.0,
        "cache_read_per_million": 0.1,
        "cache_write_per_million": 2.0,
    },
}


@dataclass(frozen=True, slots=True)
class OpenChat:
    graph: ChatGraph
    compact_at_tokens: int

    def config(self, mode: Any = "ask", *, decisions: Any = None, **budget: Any) -> RunnableConfig:
        root = build_root_runnable_config(
            thread_id=ThreadId("chat-1"),
            run_settings=RunSettings(),
            budget_settings=RunBudgetSettings(**{"max_model_calls": 20, **budget}),
            recursion_limit=1_000,
        )
        permissions = RunPermissions(mode, self.compact_at_tokens, decisions=decisions or {})

        return with_permissions(root, permissions)

    async def run(self, value: Any, config: RunnableConfig) -> tuple[ChatState, list[Any]]:
        progress = [
            piece async for piece in self.graph.astream(value, config, stream_mode="custom")
        ]
        return (await self.graph.aget_state(config)).values, progress  # type: ignore[return-value]


@pytest.fixture
def open_chat(
    tmp_path: Path,
) -> Callable[..., AbstractAsyncContextManager[OpenChat]]:
    @asynccontextmanager
    async def opened(
        server: FakeModelServer, compact_at_tokens: int = 75_000, **settings: Any
    ) -> AsyncIterator[OpenChat]:
        provider = {
            "kind": "anthropic_messages",
            "name": "anthropic",
            "api_key_environment_variable": "ANTHROPIC_API_KEY",
            "base_url": server.base_url_for(WireSurface.ANTHROPIC),
            "max_retries": 0,
            "models": [MODEL],
        }
        provider_settings = validate_settings({"provider": provider}, ProviderSettingsDocument)
        workspace = LocalWorkspace(tmp_path, hidden_variables=())
        events = EventDispatcher([], max_preview_characters=200)

        async with build_model_provider(provider_settings.provider) as model_provider:
            dependencies = ChatDependencies(
                model_client=ModelClient(model_provider, events),
                model_settings=ModelSettings(model_identifier="test-model", **settings),
                tools={tool.name: tool for tool in coding_tools(workspace, web_search_key=None)},
                workspace=workspace,
                events=events,
                compaction_request="Summarise.",
            )
            yield OpenChat(build_chat_graph(dependencies, InMemorySaver()), compact_at_tokens)

    return opened
