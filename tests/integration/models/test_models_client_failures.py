"""Integration: the failures of ``ModelClient.call`` that never retry, with the real SDK.

Contract under test (``models/model_client.py``), against ``FakeModelServer``:
- a refusal, a full context window, a reply that hit ``max_tokens`` and one cut off before its
  stop reason raise their error, after the events and the budget record;
- a Bedrock API key with a trailing newline (an illegal header value; the SDK reads this key
  itself) raises ``ModelConnectionError``, and no error beneath it holds the key;
- a call refused beforehand (a reached cap, a cost cap with an unpriced model, a model the
  provider does not list, an effort level it does not accept) sends and emits nothing;
- a stream without any message raises ``ModelResponseInvalidError`` after ``ModelCallFailed``;
- an exception that is not a model error is a bug: it propagates raw, without ``ModelCallFailed``.
The successes and rate limits are in ``test_models_client.py``.
"""

import traceback
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

import pytest

from base_harness.errors import (
    ConfigurationError,
    HarnessError,
    ModelBudgetExceededError,
    ModelConnectionError,
    ModelContextWindowExceededError,
    ModelOutputTruncatedError,
    ModelRefusalError,
    ModelResponseInvalidError,
)
from base_harness.models import ModelClient, ModelRequest, ModelSettings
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
    FakeModelServer,
    ScriptedPolicy,
    SimulatedResponse,
    WireSurface,
    max_tokens_reply,
    refusal_reply,
    text_reply,
)
from base_harness.testing.simulated_responses import DEFAULT_USAGE
from base_harness.types import (
    AgentName,
    EffortLevel,
    ModelIdentifier,
    RunIdentifier,
    ThreadId,
    TokenUsage,
    user_text_message,
)


class RecordingSink(list[HarnessEvent]):
    def handle(self, event: HarnessEvent) -> None:
        self.append(event)


type FailedCall = Callable[..., Awaitable[tuple[Any, int, list[HarnessEvent]]]]

SETTINGS = ModelSettings(model_identifier="claude-opus-5-5", max_tokens=64)
MAX_EFFORT_SETTINGS = SETTINGS.model_copy(update={"effort": EffortLevel.MAX})


@pytest.fixture
def failed_call(provider_settings_for: Callable[..., ProviderSettings]) -> FailedCall:
    """Make one call with an unpriced model; return its error, request count and events."""

    async def call(
        error_type: type[Exception],
        *,
        replies: Sequence[SimulatedResponse] = (),
        ledger: RunBudgetLedger | None = None,
        settings: ModelSettings = SETTINGS,
        surface: WireSurface = WireSurface.ANTHROPIC,
    ) -> tuple[Any, int, list[HarnessEvent]]:
        sink = RecordingSink()
        request = ModelRequest(
            scope=EventScope(ThreadId("thread-1"), RunIdentifier("run-1"), (AgentName("analyst"),)),
            settings=settings,
            system_prompt="You answer briefly.",
            messages=(user_text_message("Hello"),),
            tools=(),
            budget=ledger if ledger is not None else RunBudgetLedger(RunBudgetSettings()),
        )

        with FakeModelServer(ScriptedPolicy(replies)) as server:
            async with build_model_provider(provider_settings_for(server, surface)) as provider:
                client = ModelClient(provider, EventDispatcher([sink], max_preview_characters=200))
                with pytest.raises(error_type) as caught:
                    await client.call(request)

        return caught.value, len(server.journal.requests), sink

    return call


@pytest.mark.parametrize(
    ("reply", "error_type"),
    [
        (refusal_reply(), ModelRefusalError),
        (
            SimulatedResponse((), "model_context_window_exceeded", DEFAULT_USAGE),
            ModelContextWindowExceededError,
        ),
        (SimulatedResponse((), None, DEFAULT_USAGE), ModelResponseInvalidError),
    ],
    ids=["refusal", "context_window", "cut_off_stream"],
)
async def test_a_reply_without_an_answer_raises_the_error_of_its_stop_reason(
    failed_call: FailedCall, reply: SimulatedResponse, error_type: type[HarnessError]
) -> None:
    ledger = RunBudgetLedger(RunBudgetSettings())

    _, request_count, events = await failed_call(error_type, replies=[reply], ledger=ledger)

    assert request_count == 1
    assert [type(event) for event in events] == [ModelCallStarted, ModelCallCompleted]
    assert ledger.usage.input_tokens == DEFAULT_USAGE["input_tokens"]


async def test_a_truncated_reply_still_records_its_usage(failed_call: FailedCall) -> None:
    ledger = RunBudgetLedger(RunBudgetSettings())
    reply = max_tokens_reply("Cut off", usage={"input_tokens": 1, "output_tokens": 2})
    error, _, _ = await failed_call(ModelOutputTruncatedError, replies=[reply], ledger=ledger)

    assert error.message == "The reply hit max_tokens (64) before it finished."
    assert ledger.usage == TokenUsage(input_tokens=1, output_tokens=2)


async def test_a_malformed_bedrock_key_never_reaches_the_error(
    failed_call: FailedCall, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", "sk-CANARY\n")

    error, _, _ = await failed_call(ModelConnectionError, surface=WireSurface.BEDROCK_MANTLE)

    assert "sk-CANARY" not in "".join(traceback.format_exception(error))
    assert error.__cause__.__context__ is None


@pytest.mark.parametrize(
    ("budget", "settings", "error_type"),
    [
        (RunBudgetSettings(max_model_calls=1), SETTINGS, ModelBudgetExceededError),
        (RunBudgetSettings(max_estimated_cost=1.0), SETTINGS, ConfigurationError),
        (RunBudgetSettings(), ModelSettings(model_identifier="unlisted-1"), ConfigurationError),
        (RunBudgetSettings(), MAX_EFFORT_SETTINGS, ConfigurationError),
    ],
    ids=["reached_cap", "unpriced_under_a_cost_cap", "unlisted_model", "unaccepted_effort"],
)
async def test_a_call_refused_beforehand_sends_and_emits_nothing(
    failed_call: FailedCall,
    budget: RunBudgetSettings,
    settings: ModelSettings,
    error_type: type[HarnessError],
) -> None:
    ledger = RunBudgetLedger(budget)
    ledger.reserve_model_call(ModelIdentifier("claude-opus-5-5"), is_priced=True)

    _, request_count, events = await failed_call(error_type, ledger=ledger, settings=settings)

    assert (request_count, events) == (0, [])


async def test_a_reply_without_a_message_is_invalid(
    failed_call: FailedCall, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "base_harness.testing.wire_answers.server_sent_events",
        lambda *_, **__: b"",
    )

    error, _, events = await failed_call(ModelResponseInvalidError, replies=[text_reply("Lost.")])

    assert error.message == "anthropic: the reply held no message."
    assert [type(event) for event in events] == [ModelCallStarted, ModelCallFailed]


async def test_an_unknown_exception_propagates_raw(
    failed_call: FailedCall, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken_stream(*_: object, **__: object) -> None:
        raise RuntimeError("A bug.")

    monkeypatch.setattr("anthropic.resources.messages.AsyncMessages.stream", broken_stream)

    _, _, events = await failed_call(RuntimeError)

    assert [type(event) for event in events] == [ModelCallStarted]
