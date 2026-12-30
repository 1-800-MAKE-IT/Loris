"""Integration: ``open_harness`` wires settings into a working agent run, with the real SDK.

Contract under test (``composition/harness.py``)
-----------------------------------------------
Against ``FakeModelServer``, ``open_harness`` yields a ``Harness`` whose
``agent_dependencies`` construct a working ``ReactAgent``. A run under ``root_config`` reaches
the metrics and the JSONL file: ``metrics.finish_run`` reports the run's usage, and the JSONL
file holds its events. The application's tool is bound, the configured checkpointer is open, and
``root_config`` applies the configured recursion limit and run budget. Closing the harness
closes the provider's SDK client and the JSONL file, and undoes its logging. The application's
own prompt replaces the library's of the same name and gets the agent's ``prompt_variables``. A
wrong folder fails before the checkpoint file is created.
"""

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from base_harness.agents import AgentSettings, ReactAgent
from base_harness.checkpointing import CheckpointerKind, CheckpointerSettings
from base_harness.composition import RuntimeSettings, open_harness
from base_harness.config import HarnessDataModel
from base_harness.errors import ModelBudgetExceededError, ToolNotRegisteredError
from base_harness.models import ModelSettings
from base_harness.observability import ObservabilitySettings
from base_harness.providers import (
    AnthropicMessagesProviderSettings,
    ModelEntry,
    ProviderSettings,
)
from base_harness.runtime import RunBudgetSettings, RunSettings, read_run_context
from base_harness.testing import (
    FakeModelServer,
    ScriptedPolicy,
    emit_output_reply,
)
from base_harness.tools import NoConfiguration, ToolBindingSettings, ToolDefinition
from base_harness.types import PromptName, ThreadId, TokenUsage, ToolName


class Answer(HarnessDataModel):
    total: int


class NoArguments(HarnessDataModel):
    """The tool takes no arguments."""


def hello(arguments: NoArguments, configuration: NoConfiguration) -> str:
    return "hello"


UNUSED_PROVIDER = AnthropicMessagesProviderSettings(
    base_url="http://127.0.0.1:9",
    kind="anthropic_messages",
    name="local",
    api_key_environment_variable=None,
    models=(
        ModelEntry(
            model_identifier="claude-opus-5-5",
            wire_name="claude-opus-5-5",
            reasoning=True,
            effort_levels=(),
        ),
    ),
)
HELLO_TOOL = ToolDefinition(ToolName("hello"), "Say hello.", NoArguments, NoConfiguration, hello)


async def test_an_opened_harness_runs_an_agent_and_feeds_metrics_and_jsonl(
    tmp_path: Path, provider_settings_for: Callable[..., ProviderSettings]
) -> None:
    event_path = tmp_path / "events.jsonl"
    prompt_directory = tmp_path / "prompts"
    prompt_directory.mkdir()
    (prompt_directory / "react_agent_system.md.j2").write_text(
        "You are {{ agent_name }}. {{ tone }}", encoding="utf-8"
    )
    handlers_before = list(logging.getLogger().handlers)
    settings = RuntimeSettings(
        observability=ObservabilitySettings(jsonl_event_path=event_path, max_preview_characters=10),
        checkpointer=CheckpointerSettings(kind=CheckpointerKind.MEMORY),
        run_budget=RunBudgetSettings(max_model_calls=1),
        recursion_limit=7,
    )
    agent_settings = AgentSettings(
        name="counter",
        description="Counts apples.",
        model=ModelSettings(model_identifier="claude-opus-5-5"),
        system_prompt=PromptName("react_agent_system"),
        prompt_variables={"tone": "Be brief."},
        tools=(ToolBindingSettings(name="hello"),),
    )

    with FakeModelServer(ScriptedPolicy([emit_output_reply({"total": 3})])) as server:
        async with open_harness(
            settings,
            provider_settings_for(server),
            tool_definitions=[HELLO_TOOL],
            provided_tool_configurations={},
            prompt_directories=[prompt_directory],
            skills_directory=None,
            git_commit="abc123",
        ) as harness:
            agent = ReactAgent(
                agent_settings, output_model=Answer, dependencies=harness.agent_dependencies
            )
            assert harness.agent_dependencies.events.preview("a" * 50) == "a" * 9 + "…"
            config = harness.root_config(thread_id=ThreadId("thread-1"), run_settings=RunSettings())
            result = await agent.run("Count the apples.", config)
            checkpointer = harness.checkpointer
            metrics = harness.metrics.finish_run(read_run_context(config).run_identifier)
            client = cast(Any, harness.agent_dependencies.model_client)._provider._client

            with pytest.raises(ModelBudgetExceededError):
                await agent.run("Count them again.", config)

    server.journal.assert_no_failures()
    assert server.journal.requests[0].system_text == "You are counter. Be brief."
    assert server.journal.requests[0].tool_names == ("hello", "emit_output")
    assert isinstance(checkpointer, InMemorySaver)
    assert config["recursion_limit"] == 7
    assert result.output == Answer(total=3)
    assert metrics.total_usage == TokenUsage(input_tokens=10, output_tokens=5)
    events = [json.loads(line) for line in event_path.read_text(encoding="utf-8").splitlines()]
    assert [event["event"] for event in events][:5] == [
        "agent_run_started",
        "model_call_started",
        "model_call_completed",
        "structured_output_accepted",
        "agent_run_finished",
    ]
    assert events[0]["git_commit"] == result.git_commit == "abc123"
    assert client.is_closed()
    assert logging.getLogger().handlers == handlers_before
    event_path.unlink()  # Windows refuses to delete a file that is still open


async def test_a_wrong_folder_fails_before_the_checkpoint_file_is_created(tmp_path: Path) -> None:
    sqlite_path = tmp_path / "checkpoints" / "runs.sqlite"
    settings = RuntimeSettings(
        checkpointer=CheckpointerSettings(kind=CheckpointerKind.SQLITE, sqlite_path=sqlite_path),
        run_budget=RunBudgetSettings(),
    )

    with pytest.raises(FileNotFoundError):
        async with open_harness(
            settings,
            UNUSED_PROVIDER,
            tool_definitions=(),
            provided_tool_configurations={},
            prompt_directories=(),
            skills_directory=tmp_path / "missing",
            git_commit=None,
        ):
            pass

    assert not sqlite_path.parent.exists()


async def test_run_time_values_for_an_unknown_tool_are_refused() -> None:
    with pytest.raises(ToolNotRegisteredError, match="sqlite_qeury"):
        async with open_harness(
            RuntimeSettings(
                checkpointer=CheckpointerSettings(kind=CheckpointerKind.NONE),
                run_budget=RunBudgetSettings(),
            ),
            UNUSED_PROVIDER,
            tool_definitions=(),
            provided_tool_configurations={ToolName("sqlite_qeury"): {}},
            prompt_directories=(),
            skills_directory=None,
            git_commit=None,
        ):
            pass
