"""Integration: the exact requests a gated agent sends, compared with recorded ones.

Contract under test
-------------------
One scripted run of a ``GatedReactAgent`` covers every request shape: a thinking block sent
back unchanged, text beside a tool call, failed and successful tool results, a rejected
output, the gate's structured output, and effort. On each Claude endpoint, every request
(path, protocol headers and body) must equal ``recorded_requests/<endpoint>.json``.

The recordings were made before the library had its own message format. They prove that
translating to and from that format changes nothing on the wire: a changed byte would lose the
prompt cache and could invalidate thinking blocks. A deliberate change edits the recording
in the same commit; any other difference is a bug.

The test uses its own prompts, so editing a library prompt never touches a recording. Tool
call ids are random, so they are renamed to ``call-1``, ``call-2``... in order of appearance.
"""

import json
import re
from pathlib import Path

import pytest

from base_harness.agents import AgentSettings, GatedReactAgent, GateSettings
from base_harness.checkpointing import CheckpointerKind, CheckpointerSettings
from base_harness.composition import RuntimeSettings, open_harness
from base_harness.config import HarnessDataModel
from base_harness.errors import ToolExecutionError
from base_harness.models import ModelSettings
from base_harness.providers import (
    AnthropicProviderSettings,
    BedrockProviderSettings,
    ProviderSettings,
)
from base_harness.runtime import RunBudgetSettings, RunSettings
from base_harness.testing import (
    ClaudeSurface,
    FakeClaudeServer,
    RecordedRequest,
    RoutedPolicy,
    ScriptedPolicy,
    SimulatedResponse,
    emit_output_reply,
    text_reply,
    tool_use_reply,
)
from base_harness.tools import NoConfiguration, ToolBindingSettings, ToolDefinition
from base_harness.types import EffortLevel, PromptName, ThreadId, ToolName

RECORDINGS_DIRECTORY = Path(__file__).parent / "recorded_requests"
PROTOCOL_HEADERS = ("anthropic-beta", "anthropic-version", "content-type")
TOOL_CALL_IDENTIFIER = re.compile(r"toolu_[0-9a-f]{32}")

PROMPTS = {
    "counter_system": "You are a counter.",
    "reviewer_system": "You are a reviewer.",
    "review_request": "{{ task }}\n{{ transcript }}\n{{ candidate_output_json }}",
}


# ---- The agent under test -------------------------------------------------------------------


class Total(HarnessDataModel):
    total: int


class BasketArguments(HarnessDataModel):
    basket: str


def count_basket(arguments: BasketArguments, configuration: NoConfiguration) -> str:
    if arguments.basket == "missing":
        raise ToolExecutionError("There is no such basket.")

    return "3 apples — all red"


COUNT_TOOL = ToolDefinition(
    ToolName("count_basket"), "Count a basket.", BasketArguments, NoConfiguration, count_basket
)

RUNTIME_SETTINGS = RuntimeSettings(
    checkpointer=CheckpointerSettings(kind=CheckpointerKind.MEMORY),
    run_budget=RunBudgetSettings(),
)
AGENT_SETTINGS = AgentSettings(
    name="counter",
    description="Counts apples.",
    model=ModelSettings(model_identifier="claude-opus-5-5", effort=EffortLevel.HIGH),
    system_prompt=PromptName("counter_system"),
    tools=(ToolBindingSettings(name="count_basket"),),
)
GATE_SETTINGS = GateSettings(
    model=ModelSettings(model_identifier="claude-sonnet-5-5", max_tokens=2000),
    system_prompt=PromptName("reviewer_system"),
    review_prompt=PromptName("review_request"),
    transcript_max_characters=2000,
)


def scripted_policy() -> RoutedPolicy:
    """A thinking tool call, a failing one, a bad output, a rejected output and a good one."""
    call = tool_use_reply("count_basket", {"basket": "left"}, text="Counting.")
    thinking = {"type": "thinking", "thinking": "", "signature": "signed-by-the-model"}
    thinking_reply = SimulatedResponse((thinking, *call.content), call.stop_reason, call.usage)

    return RoutedPolicy(
        {
            "You are a counter.": ScriptedPolicy(
                [
                    thinking_reply,
                    tool_use_reply("count_basket", {"basket": "missing"}),
                    emit_output_reply({"total": "three"}),
                    emit_output_reply({"total": 2}),
                    emit_output_reply({"total": 3}),
                ]
            ),
            "You are a reviewer.": ScriptedPolicy(
                [text_reply('{"approved": false, "feedback": "Count again."}')]
            ),
        }
    )


def provider_settings_for(surface: ClaudeSurface, base_url: str) -> ProviderSettings:
    if surface is ClaudeSurface.ANTHROPIC:
        return AnthropicProviderSettings(kind="anthropic", base_url=base_url, max_retries=0)

    return BedrockProviderSettings(
        kind="bedrock",
        aws_region="us-east-1",
        endpoint="mantle" if surface is ClaudeSurface.BEDROCK_MANTLE else "runtime",
        model_identifier_prefix="global.anthropic.",
        base_url=base_url,
        max_retries=0,
    )


# ---- Reading what was sent ------------------------------------------------------------------


def described(requests: tuple[RecordedRequest, ...]) -> object:
    """The requests as plain data, with the random tool call ids renamed."""
    text = json.dumps(
        [
            {
                "path": request.path,
                "headers": {
                    name: value
                    for name, value in request.headers.items()
                    if name in PROTOCOL_HEADERS
                },
                "body": request.body,
            }
            for request in requests
        ]
    )

    for position, identifier in enumerate(dict.fromkeys(TOOL_CALL_IDENTIFIER.findall(text)), 1):
        text = text.replace(identifier, f"call-{position}")

    return json.loads(text)


async def requests_of_one_run(surface: ClaudeSurface, prompt_directory: Path) -> object:
    for name, text in PROMPTS.items():
        (prompt_directory / f"{name}.md.j2").write_text(text, encoding="utf-8")

    with FakeClaudeServer(scripted_policy()) as server:
        async with open_harness(
            RUNTIME_SETTINGS,
            provider_settings_for(surface, server.base_url_for(surface)),
            tool_definitions=[COUNT_TOOL],
            provided_tool_configurations={},
            prompt_directories=[prompt_directory],
            skills_directory=None,
            git_commit=None,
        ) as harness:
            agent = GatedReactAgent(
                AGENT_SETTINGS,
                GATE_SETTINGS,
                output_model=Total,
                dependencies=harness.agent_dependencies,
            )
            config = harness.root_config(thread_id=ThreadId("thread-1"), run_settings=RunSettings())
            result = await agent.run("Count the apples.", config)

    server.journal.assert_no_failures()
    assert result.output == Total(total=3)

    return described(server.journal.requests)


# ---- The comparison -------------------------------------------------------------------------


@pytest.mark.parametrize("surface", list(ClaudeSurface))
async def test_a_run_sends_exactly_the_recorded_requests(
    surface: ClaudeSurface, tmp_path: Path
) -> None:
    recording = (RECORDINGS_DIRECTORY / f"{surface}.json").read_text(encoding="utf-8")

    assert await requests_of_one_run(surface, tmp_path) == json.loads(recording)
