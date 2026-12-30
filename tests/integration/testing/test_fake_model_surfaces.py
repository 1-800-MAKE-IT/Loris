"""Integration: the real SDK client of each surface creates and streams against the fake.

Contract under test
-------------------
On each Claude surface (``ANTHROPIC``, ``BEDROCK_MANTLE``, ``BEDROCK_RUNTIME``), with the real
SDK client built by the ``client_for`` fixture, ``messages.create`` and
``messages.stream(...).get_final_message()`` both return exactly the scripted reply: its
content blocks (characters outside ASCII included), stop reason and usage. The journal
records the request with its surface, its model id (from the body, or decoded from the path
on bedrock-runtime) and whether it streamed, and no protocol violation. The OpenAI surface
answers ``AsyncOpenAI`` with the same reply as Responses items, whole or streamed.
"""

from collections.abc import Callable

import pytest
from anthropic import AsyncAnthropic, AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle
from anthropic.types import Message, MessageParam
from openai import AsyncOpenAI
from openai.types.responses import EasyInputMessageParam

from base_harness.testing import (
    FakeModelServer,
    ScriptedPolicy,
    WireSurface,
    tool_use_reply,
)

type ClaudeClient = AsyncAnthropic | AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock
type ClientFactory = Callable[[FakeModelServer, WireSurface], ClaudeClient]

# An id with a slash: the SDK escapes it in the bedrock-runtime path.
CLAUDE_SURFACES = (
    WireSurface.ANTHROPIC,
    WireSurface.BEDROCK_MANTLE,
    WireSurface.BEDROCK_RUNTIME,
)
MODEL = "inference-profile/claude-opus-5-5"
QUESTION: list[MessageParam] = [{"role": "user", "content": "Weather in Zürich?"}]
OPENAI_QUESTION: EasyInputMessageParam = {"role": "user", "content": "Weather in Zürich?"}


@pytest.mark.parametrize("streaming", [False, True], ids=["create", "stream"])
@pytest.mark.parametrize("surface", CLAUDE_SURFACES)
async def test_the_sdk_rebuilds_the_scripted_reply(
    surface: WireSurface, streaming: bool, client_for: ClientFactory
) -> None:
    reply = tool_use_reply("get_weather", {"city": "Zürich"}, text="Checking… 🌦")

    message: Message

    with FakeModelServer(ScriptedPolicy([reply])) as server:
        messages = client_for(server, surface).messages

        if streaming:
            async with messages.stream(model=MODEL, max_tokens=64, messages=QUESTION) as stream:
                message = await stream.get_final_message()
        else:
            message = await messages.create(model=MODEL, max_tokens=64, messages=QUESTION)

    server.journal.assert_no_failures()
    assert [block.to_dict() for block in message.content] == list(reply.content)
    assert message.stop_reason == reply.stop_reason
    assert message.usage.to_dict() == reply.usage

    [request] = server.journal.requests
    assert (request.surface, request.model_identifier) == (surface, MODEL)
    assert request.streaming is streaming


async def test_the_openai_sdk_reads_the_scripted_reply_whole_or_streamed() -> None:
    replies = [
        tool_use_reply("get_weather", {"city": "Zürich"}, text="Checking… 🌦") for _ in range(2)
    ]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        base_url = server.base_url_for(WireSurface.OPENAI_RESPONSES)

        async with AsyncOpenAI(base_url=base_url, max_retries=0) as client:
            responses = client.responses
            whole = await responses.create(
                model=MODEL, max_output_tokens=64, store=False, input=[OPENAI_QUESTION]
            )
            stream = await responses.create(
                model=MODEL, max_output_tokens=64, store=False, input=[OPENAI_QUESTION], stream=True
            )
            events = [event async for event in stream]

    server.journal.assert_no_failures()
    final = events[-1]
    assert final.type == "response.completed"

    for response in (whole, final.response):
        assert response.output_text == "Checking… 🌦"
        call = response.output[-1]
        assert call.type == "function_call"
        assert (call.name, call.arguments) == ("get_weather", '{"city": "Zürich"}')
