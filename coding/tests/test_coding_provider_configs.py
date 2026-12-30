"""Integration: every shipped provider config runs a gated tool loop, on its first model.

Contract under test (``coding_harness/configs/providers/*.yaml``):
- each file loads, and a new file must be added to ``SURFACES`` here;
- with only its address changed, to the fake server's, an agent on its first model makes a tool
  call, has its output reviewed and finishes. The fake server enforces the rules of the
  format, and the reply's reasoning, written as that provider writes it, goes back unchanged
  (DeepSeek and Claude refuse or degrade a tool loop that drops it).

No key is needed: each key variable is set to a fake value.
"""

from dataclasses import replace
from pathlib import Path

import pytest

import coding_harness
from base_harness.agents import AgentSettings, GatedReactAgent, GateSettings
from base_harness.checkpointing import CheckpointerKind, CheckpointerSettings
from base_harness.composition import RuntimeSettings, open_harness
from base_harness.config import HarnessDataModel, load_settings
from base_harness.models import ModelSettings
from base_harness.providers import ProviderSettingsDocument
from base_harness.runtime import RunBudgetSettings, RunSettings
from base_harness.testing import (
    FakeModelServer,
    RoutedPolicy,
    ScriptedPolicy,
    WireSurface,
    emit_output_reply,
    text_reply,
    tool_use_reply,
)
from base_harness.tools import NoConfiguration, ToolBindingSettings, ToolDefinition
from base_harness.types import PromptName, ThreadId, ToolName

CONFIG_DIRECTORY = Path(coding_harness.__file__).parent / "configs" / "providers"

ENCRYPTED = {"type": "thinking", "thinking": "", "signature": "signed-by-the-model"}
PLAIN = {"type": "thinking", "thinking": "I should add them.", "signature": ""}

# Each file's surface, and how its provider writes reasoning.
SURFACES = {
    "anthropic.yaml": (WireSurface.ANTHROPIC, ENCRYPTED),
    "bedrock.yaml": (WireSurface.BEDROCK_RUNTIME, ENCRYPTED),
    "deepseek.yaml": (WireSurface.OPENAI_RESPONSES, PLAIN),
    "local.yaml": (WireSurface.ANTHROPIC, PLAIN),
    "openai.yaml": (WireSurface.OPENAI_RESPONSES, ENCRYPTED),
}


class Total(HarnessDataModel):
    total: int


class AddArguments(HarnessDataModel):
    first: int
    second: int


def add(arguments: AddArguments, configuration: NoConfiguration) -> str:
    return str(arguments.first + arguments.second)


ADD_TOOL = ToolDefinition(ToolName("add"), "Add two numbers.", AddArguments, NoConfiguration, add)


def test_every_shipped_config_is_covered() -> None:
    assert {path.name for path in CONFIG_DIRECTORY.glob("*.yaml")} == set(SURFACES)


@pytest.mark.parametrize("file_name", list(SURFACES))
async def test_a_gated_tool_loop_passes_on(
    file_name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    surface, reasoning = SURFACES[file_name]
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fake-deepseek-api-key")

    for name, text in {"adder": "You add.", "reviewer": "You review.", "review": "Check."}.items():
        (tmp_path / f"{name}.md.j2").write_text(text, encoding="utf-8")

    # ---- The scripted model: reason and call a tool, then answer; the reviewer approves ----
    call = tool_use_reply("add", {"first": 1, "second": 2})
    policy = RoutedPolicy(
        {
            "You add.": ScriptedPolicy(
                [
                    replace(call, content=(reasoning, *call.content)),
                    emit_output_reply({"total": 3}),
                ]
            ),
            "You review.": ScriptedPolicy([text_reply('{"approved": true, "feedback": ""}')]),
        }
    )

    # ---- The run, on the file's first model ----
    provider_settings = load_settings(
        CONFIG_DIRECTORY / file_name, ProviderSettingsDocument
    ).provider
    model = ModelSettings(model_identifier=provider_settings.models[0].model_identifier)

    with FakeModelServer(policy) as server:
        async with open_harness(
            RuntimeSettings(
                checkpointer=CheckpointerSettings(kind=CheckpointerKind.NONE),
                run_budget=RunBudgetSettings(),
            ),
            provider_settings.model_copy(update={"base_url": server.base_url_for(surface)}),
            tool_definitions=[ADD_TOOL],
            provided_tool_configurations={},
            prompt_directories=[tmp_path],
            skills_directory=None,
            git_commit=None,
        ) as harness:
            agent = GatedReactAgent(
                AgentSettings(
                    name="adder",
                    description="Adds.",
                    model=model,
                    system_prompt=PromptName("adder"),
                    tools=(ToolBindingSettings(name="add"),),
                ),
                GateSettings(
                    model=model,
                    system_prompt=PromptName("reviewer"),
                    review_prompt=PromptName("review"),
                ),
                output_model=Total,
                dependencies=harness.agent_dependencies,
            )
            config = harness.root_config(thread_id=ThreadId("thread-1"), run_settings=RunSettings())
            result = await agent.run("Add 1 and 2.", config)

    # ---- The answer, and the reasoning sent back ----
    server.journal.assert_no_failures()
    assert result.output == Total(total=3)

    second_request = str(server.journal.requests[1].messages)
    assert (reasoning["signature"] or reasoning["thinking"]) in second_request
