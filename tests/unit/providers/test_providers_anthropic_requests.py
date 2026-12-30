"""Unit tests for a neutral request written in the Anthropic Messages format.

Contract under test (``providers/anthropic_requests.py``):
- the minimal request, without a cache lifetime, is pinned exactly: no markers, no thinking;
- a cache lifetime marks the system block and the last block of the last message, and leaves
  the request itself untouched;
- tools, reasoning, effort and the output schema are placed as the contract says;
- a reply of the same provider goes back exactly as received; one of another provider is
  rebuilt from its blocks, with arguments that are not a JSON object wrapped in one.
The function is pure, so no server or provider is involved.
"""

import copy
from collections.abc import Callable
from typing import Any, cast

from base_harness.providers import CompletionRequest
from base_harness.providers.anthropic_requests import messages_parameters
from base_harness.types import ConversationMessage, EffortLevel, ToolDescription, ToolName

type RequestFactory = Callable[..., CompletionRequest]
type Conversation = Callable[[str], tuple[ConversationMessage, ...]]

FAILED_RESULT = {
    "type": "tool_result",
    "tool_use_id": "call_1",
    "content": "Not found.",
    "is_error": True,
}


def test_the_minimal_request(completion_request: RequestFactory) -> None:
    parameters = messages_parameters(
        completion_request(), provider_name="anthropic", cache_lifetime=None
    )

    assert parameters == {
        "model": "wire.name",
        "max_tokens": 512,
        "system": [{"type": "text", "text": "You plan the work."}],
        "messages": [{"role": "user", "content": [{"type": "text", "text": "Plan the report."}]}],
    }


def test_a_cache_lifetime_marks_the_system_prompt_and_the_end_of_the_conversation(
    completion_request: RequestFactory, tool_conversation: Conversation
) -> None:
    request = completion_request(messages=tool_conversation("anthropic"))
    before = copy.deepcopy(request)

    parameters = messages_parameters(request, provider_name="anthropic", cache_lifetime="1h")

    marker = {"type": "ephemeral", "ttl": "1h"}
    assert parameters["system"] == [
        {"type": "text", "text": "You plan the work.", "cache_control": marker}
    ]
    assert parameters["messages"] == [
        {"role": "user", "content": [{"type": "text", "text": "Go."}]},
        {"role": "assistant", "content": [{"exact": "reply"}]},
        {"role": "user", "content": [{**FAILED_RESULT, "cache_control": marker}]},
    ]
    assert "cache_control" not in parameters
    assert request == before


def test_tools_reasoning_effort_and_schema_are_placed(completion_request: RequestFactory) -> None:
    schema = {"type": "object"}
    request = completion_request(
        reasoning=True,
        effort=EffortLevel.HIGH,
        tools=(ToolDescription(ToolName("lookup"), "Look up.", schema),),
        output_schema=schema,
    )

    parameters = messages_parameters(request, provider_name="anthropic", cache_lifetime=None)

    assert parameters["tools"] == [
        {"name": "lookup", "description": "Look up.", "input_schema": schema}
    ]
    assert parameters["tool_choice"] == {"type": "auto"}
    assert parameters["thinking"] == {"type": "adaptive"}
    assert parameters["output_config"] == {
        "effort": "high",
        "format": {"type": "json_schema", "schema": schema},
    }


def test_a_reply_of_another_provider_is_rebuilt_from_its_blocks(
    completion_request: RequestFactory, tool_conversation: Conversation
) -> None:
    request = completion_request(messages=tool_conversation("openai"))

    parameters = messages_parameters(request, provider_name="anthropic", cache_lifetime=None)

    assert parameters["messages"] == [
        {"role": "user", "content": [{"type": "text", "text": "Go."}]},
        {
            "role": "assistant",
            "content": [
                {"type": "text", "text": "Looking."},
                {"type": "tool_use", "id": "call_1", "name": "lookup", "input": {"term": "café"}},
            ],
        },
        {"role": "user", "content": [FAILED_RESULT]},
    ]


def test_arguments_that_are_not_an_object_are_wrapped_when_rebuilt(
    completion_request: RequestFactory, tool_conversation: Conversation
) -> None:
    task, reply, result = tool_conversation("openai")
    call = {**reply["content"][1], "arguments": "{broken"}
    broken_reply = cast(ConversationMessage, {**reply, "content": [call]})
    request = completion_request(messages=(task, broken_reply, result))

    parameters = messages_parameters(request, provider_name="anthropic", cache_lifetime=None)

    messages = cast(list[Any], parameters["messages"])
    assert messages[1]["content"][0]["input"] == {"invalid_arguments": "{broken"}
