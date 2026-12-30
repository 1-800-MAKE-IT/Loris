"""Integration: how ``OpenAIResponsesProvider`` reads replies and failures, with the real SDK.

Contract under test (``providers/openai_replies.py`` and ``openai_responses_provider.py``):
- a reply with reasoning, text and a call becomes text and tool-call blocks, beside every item
  as received; cached tokens are taken out of the input count;
- a refusal is ``REFUSED``, and a reply that hit the token limit is ``TRUNCATED``;
- arguments that are not a JSON object stay as text, and empty text gives no block;
- a stream without its final event, or with an event that is not JSON, is invalid;
- a failure reported inside a stream becomes the error that its code stands for.
The round trip, the authorization and HTTP errors are in
``test_providers_fake_server_round_trip.py``.
"""

from collections.abc import Awaitable, Callable
from dataclasses import replace

import pytest

from base_harness.errors import (
    ModelError,
    ModelOverloadedError,
    ModelRateLimitError,
    ModelRequestInvalidError,
    ModelResponseInvalidError,
)
from base_harness.providers import (
    CompletionReply,
    CompletionRequest,
    ProviderSettings,
    build_model_provider,
)
from base_harness.testing import (
    FakeModelServer,
    ScriptedPolicy,
    SimulatedResponse,
    WireSurface,
    max_tokens_reply,
    refusal_reply,
    text_reply,
    tool_use_reply,
)
from base_harness.testing.stream_encoding import framed_events
from base_harness.types import StopReason, TokenUsage, tool_calls_in_message, user_text_message

type Complete = Callable[[SimulatedResponse], Awaitable[CompletionReply]]


@pytest.fixture
def complete(provider_settings_for: Callable[..., ProviderSettings]) -> Complete:
    """Make one call that the fake server answers with the given reply."""

    async def call(reply: SimulatedResponse) -> CompletionReply:
        with FakeModelServer(ScriptedPolicy([reply])) as server:
            settings = provider_settings_for(server, WireSurface.OPENAI_RESPONSES)
            request = CompletionRequest(
                model=settings.models[0],
                max_tokens=64,
                effort=None,
                system_prompt="You answer briefly.",
                messages=(user_text_message("Hello"),),
                tools=(),
                output_schema=None,
            )

            async with build_model_provider(settings) as provider:
                return await provider.complete(request)

    return call


# ---- Replies ----


async def test_a_reply_becomes_blocks_beside_its_exact_items(complete: Complete) -> None:
    usage = {
        "input_tokens": 100,
        "output_tokens": 7,
        "cache_read_input_tokens": 40,
        "cache_creation_input_tokens": 5,
    }
    scripted = tool_use_reply("add", {"a": 1}, text="Adding.", usage=usage)
    thinking = {"type": "thinking", "thinking": "", "signature": "encrypted"}
    reply = await complete(replace(scripted, content=(thinking, *scripted.content)))

    [tool_call] = tool_calls_in_message(reply.message)
    assert reply.message["content"][0] == {"type": "text", "text": "Adding."}
    assert (tool_call.tool_name, tool_call.arguments) == ("add", {"a": 1})
    assert reply.stop_reason is StopReason.TOOL_CALLS
    assert reply.usage == TokenUsage(
        input_tokens=100,
        cache_read_input_tokens=40,
        cache_write_input_tokens=5,
        output_tokens=7,
    )

    native_items = reply.message["native_reply"]["content"]
    assert [item["type"] for item in native_items] == ["reasoning", "message", "function_call"]
    assert native_items[0]["encrypted_content"] == "encrypted"


@pytest.mark.parametrize(
    ("scripted", "stop_reason"),
    [
        (text_reply("Hi."), StopReason.COMPLETED),
        (refusal_reply(), StopReason.REFUSED),
        (max_tokens_reply("Cut"), StopReason.TRUNCATED),
    ],
    ids=["completed", "refused", "truncated"],
)
async def test_each_ending_has_its_stop_reason(
    complete: Complete, scripted: SimulatedResponse, stop_reason: StopReason
) -> None:
    assert (await complete(scripted)).stop_reason is stop_reason


@pytest.mark.parametrize("arguments", ["[1]", '{"a": 1,}', ""], ids=["list", "malformed", "empty"])
async def test_arguments_that_are_not_an_object_stay_as_text(
    complete: Complete, arguments: str
) -> None:
    empty_text = {"type": "text", "text": ""}
    call = {"type": "tool_use", "id": "toolu_1", "name": "add", "input": arguments}

    reply = await complete(replace(tool_use_reply("add", {}), content=(empty_text, call)))

    [block] = reply.message["content"]
    assert block["type"] == "tool_call"
    assert block["arguments"] == arguments
    assert reply.usage.output_tokens > 0


# ---- Failures ----


async def test_an_event_that_is_not_json_is_invalid(
    complete: Complete, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "base_harness.testing.wire_answers.response_events",
        lambda _: b"event: response.created\ndata: {broken\n\n",
    )

    with pytest.raises(ModelResponseInvalidError, match="not valid JSON"):
        await complete(text_reply("Never sent."))


async def test_a_stream_without_its_final_event_is_invalid(complete: Complete) -> None:
    with pytest.raises(ModelResponseInvalidError):
        await complete(replace(text_reply("Cut"), stop_reason=None))


def failed_event(code: str) -> dict[str, object]:
    return {"type": "response.failed", "response": {"error": {"code": code, "message": "Broke."}}}


@pytest.mark.parametrize(
    ("event", "error_type"),
    [
        (failed_event("server_error"), ModelOverloadedError),
        (failed_event("rate_limit_exceeded"), ModelRateLimitError),
        (failed_event("invalid_prompt"), ModelRequestInvalidError),
        ({"type": "error", "message": "Broke.", "code": None}, ModelOverloadedError),
        ({"type": "error", "error": {"message": "Broke."}}, ModelOverloadedError),
    ],
    ids=["server_error", "rate_limit", "bad_request", "error_event", "error_body"],
)
async def test_a_failure_inside_the_stream_has_its_error(
    complete: Complete,
    monkeypatch: pytest.MonkeyPatch,
    event: dict[str, object],
    error_type: type[ModelError],
) -> None:
    monkeypatch.setattr(
        "base_harness.testing.wire_answers.response_events", lambda _: framed_events([event])
    )

    with pytest.raises(error_type, match=r"openai: .*Broke") as caught:
        await complete(text_reply("Never sent."))

    assert type(caught.value) is error_type
