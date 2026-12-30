"""Integration: ``ModelClient.call`` against ``FakeClaudeServer``, with the real SDK clients.

Contract under test (``models/model_client.py``), in order:
- a text reply gives usage, exact cost, the ledger record and both events;
- a tool call is in the reply's message, beside the provider's exact reply;
- two rate limits are retried (``max_retries=2``); a third raises ``ModelRateLimitError`` from the
  SDK error, after ``ModelCallFailed``;
- only the request carries the wire name of the model, and an unpriced call has no cost.
``test_models_client_failures.py`` has the other failures.
"""

from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from typing import Any

import anthropic
import pytest

from base_harness.errors import ModelRateLimitError
from base_harness.models import ModelClient, ModelRequest, ModelResponse, ModelSettings
from base_harness.observability import (
    EventDispatcher,
    EventScope,
    HarnessEvent,
    ModelCallCompleted,
    ModelCallFailed,
    ModelCallStarted,
)
from base_harness.providers import ProviderSettings, build_model_provider
from base_harness.runtime import RunBudgetLedger, RunBudgetSettings
from base_harness.testing import (
    ClaudeSurface,
    FakeClaudeServer,
    ScriptedPolicy,
    rate_limited,
    text_reply,
    tool_use_reply,
)
from base_harness.types import (
    AgentName,
    ModelIdentifier,
    RunIdentifier,
    StopReason,
    ThreadId,
    TokenUsage,
    ToolDescription,
    ToolName,
    tool_calls_in_message,
    user_text_message,
)

NEUTRAL_MODEL = ModelIdentifier("claude-opus-5-5")
SCOPE = EventScope(ThreadId("thread-1"), RunIdentifier("run-1"), (AgentName("analyst"),))
PRICED_MODEL = {
    "model_identifier": NEUTRAL_MODEL,
    "wire_name": NEUTRAL_MODEL,
    "reasoning": True,
    "effort_levels": [],
    "price": {
        "input_per_million": 4.0,
        "output_per_million": 20.0,
        "cache_read_per_million": 0.5,
        "cache_write_per_million": 5.0,
    },
}
LOOKUP_TOOL = ToolDescription(ToolName("lookup"), "Look up.", {"type": "object"})

type SettingsFactory = Callable[..., ProviderSettings]


class RecordingSink(list[HarnessEvent]):
    def handle(self, event: HarnessEvent) -> None:
        self.append(event)


def model_request(ledger: RunBudgetLedger, *tools: ToolDescription) -> ModelRequest:
    return ModelRequest(
        scope=SCOPE,
        settings=ModelSettings(model_identifier=NEUTRAL_MODEL, max_tokens=64),
        system_prompt="You answer briefly.",
        messages=(user_text_message("Hello"),),
        tools=tools,
        budget=ledger,
    )


async def call_model(
    settings: ProviderSettings, request: ModelRequest, sink: RecordingSink
) -> ModelResponse:
    async with build_model_provider(settings) as provider:
        events = EventDispatcher([sink], max_preview_characters=200)
        return await ModelClient(provider, events).call(request)


async def test_a_text_reply_gives_usage_cost_the_ledger_record_and_both_events(
    provider_settings_for: SettingsFactory,
) -> None:
    counts = {"input_tokens": 1000, "output_tokens": 200, "cache_read_input_tokens": 400}
    reply_usage = {**counts, "cache_creation_input_tokens": 300}
    sink = RecordingSink()
    ledger = RunBudgetLedger(RunBudgetSettings(max_estimated_cost=1.0))
    with FakeClaudeServer(ScriptedPolicy([text_reply("Hi.", usage=reply_usage)])) as server:
        settings = provider_settings_for(server, models=[PRICED_MODEL])
        response = await call_model(settings, model_request(ledger), sink)

    usage = TokenUsage(**counts, cache_write_input_tokens=300)
    cost = (1000 * 4.0 + 200 * 20.0 + 400 * 0.5 + 300 * 5.0) / 1e6
    assert response.usage == usage
    assert (ledger.model_call_count, ledger.usage, ledger.estimated_cost) == (1, usage, cost)
    started, completed = sink
    assert started == ModelCallStarted(SCOPE, started.occurred_at, NEUTRAL_MODEL, "anthropic")
    assert isinstance(completed, ModelCallCompleted)
    assert (completed.model_identifier, completed.usage) == (NEUTRAL_MODEL, usage)
    assert (completed.estimated_cost, completed.text_preview) == (cost, "Hi.")
    assert (completed.stop_reason, completed.latency_seconds > 0) == (StopReason.COMPLETED, True)


async def test_a_tool_call_is_in_the_message_beside_the_exact_reply(
    provider_settings_for: SettingsFactory,
) -> None:
    sink = RecordingSink()
    reply = tool_use_reply("lookup", {"term": "cache"})
    with FakeClaudeServer(ScriptedPolicy([reply])) as server:
        request = model_request(RunBudgetLedger(RunBudgetSettings()), LOOKUP_TOOL)
        response = await call_model(provider_settings_for(server), request, sink)

    [tool_call] = tool_calls_in_message(response.message)
    assert (tool_call.tool_name, dict(tool_call.arguments)) == ("lookup", {"term": "cache"})
    assert response.message["native_reply"] == {
        "provider_name": "anthropic",
        "content": list(reply.content),
    }
    completed = sink[-1]
    assert isinstance(completed, ModelCallCompleted)
    assert completed.stop_reason is StopReason.TOOL_CALLS


@pytest.mark.parametrize(
    ("rate_limit_count", "expectation"),
    [(2, nullcontext()), (3, pytest.raises(ModelRateLimitError))],
)
async def test_rate_limits_are_retried_by_the_sdk_then_translated(
    provider_settings_for: SettingsFactory,
    rate_limit_count: int,
    expectation: AbstractContextManager[Any],
) -> None:
    sink = RecordingSink()
    policy = ScriptedPolicy([rate_limited()] * rate_limit_count + [text_reply("Done.")])
    with FakeClaudeServer(policy) as server, expectation as caught:
        request = model_request(RunBudgetLedger(RunBudgetSettings()))
        await call_model(provider_settings_for(server, max_retries=2), request, sink)

    last_event = ModelCallCompleted if caught is None else ModelCallFailed
    assert len(server.journal.requests) == 3
    assert [type(event) for event in sink] == [ModelCallStarted, last_event]
    if caught is not None:
        assert isinstance(caught.value.__cause__, anthropic.RateLimitError)
        assert isinstance(sink[-1], ModelCallFailed)
        assert sink[-1].error_code == ModelRateLimitError.error_code


async def test_events_carry_the_neutral_model_id_and_the_request_the_wire_name(
    provider_settings_for: SettingsFactory,
) -> None:
    sink = RecordingSink()
    with FakeClaudeServer(ScriptedPolicy([text_reply("Hi.")])) as server:
        settings = provider_settings_for(server, ClaudeSurface.BEDROCK_RUNTIME)
        await call_model(settings, model_request(RunBudgetLedger(RunBudgetSettings())), sink)

    [sent] = server.journal.requests
    assert (sent.model_identifier, sent.streaming) == (f"global.anthropic.{NEUTRAL_MODEL}", True)
    started, completed = sink
    assert isinstance(started, ModelCallStarted)
    assert isinstance(completed, ModelCallCompleted)
    assert started.model_identifier == completed.model_identifier == NEUTRAL_MODEL
    assert completed.estimated_cost is None
