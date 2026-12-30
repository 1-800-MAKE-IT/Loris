"""Unit tests for a neutral request written in the OpenAI Responses format.

Contract under test (``providers/openai_requests.py``):
- the minimal request is pinned exactly: nothing is stored, no tools, no reasoning;
- tools, encrypted reasoning, effort and the output schema are placed as the contract says;
- a reply of the same provider goes back exactly as received; one of another provider is
  rebuilt from its blocks. A failed tool result starts with ``Error: `` either way.
The function is pure, so no server or provider is involved.
"""

from collections.abc import Callable

import pytest

from base_harness.providers import CompletionRequest
from base_harness.providers.openai_requests import responses_parameters
from base_harness.types import ConversationMessage, EffortLevel, ToolDescription, ToolName

type RequestFactory = Callable[..., CompletionRequest]
type Conversation = Callable[[str], tuple[ConversationMessage, ...]]

REBUILT_REPLY = [
    {"type": "message", "role": "assistant", "content": "Looking."},
    {
        "type": "function_call",
        "call_id": "call_1",
        "name": "lookup",
        "arguments": '{"term": "café"}',
    },
]


def test_the_minimal_request(completion_request: RequestFactory) -> None:
    parameters = responses_parameters(completion_request(), provider_name="openai")

    assert parameters == {
        "model": "wire.name",
        "max_output_tokens": 512,
        "store": False,
        "instructions": "You plan the work.",
        "input": [{"type": "message", "role": "user", "content": "Plan the report."}],
    }


def test_tools_reasoning_effort_and_schema_are_placed(completion_request: RequestFactory) -> None:
    schema = {"type": "object"}
    request = completion_request(
        reasoning=True,
        effort=EffortLevel.HIGH,
        tools=(ToolDescription(ToolName("lookup"), "Look up.", schema),),
        output_schema=schema,
    )

    parameters = responses_parameters(request, provider_name="openai")

    assert parameters["tools"] == [
        {
            "type": "function",
            "name": "lookup",
            "description": "Look up.",
            "parameters": schema,
            "strict": False,
        }
    ]
    assert parameters["tool_choice"] == "auto"
    assert parameters["include"] == ["reasoning.encrypted_content"]
    assert parameters["reasoning"] == {"effort": "high"}
    assert parameters["text"] == {
        "format": {"type": "json_schema", "name": "output", "schema": schema, "strict": True}
    }


@pytest.mark.parametrize(
    ("native_provider", "reply_items"),
    [("openai", [{"exact": "reply"}]), ("anthropic", REBUILT_REPLY)],
    ids=["same_provider", "another_provider"],
)
def test_a_reply_goes_back_exactly_or_rebuilt(
    completion_request: RequestFactory,
    tool_conversation: Conversation,
    native_provider: str,
    reply_items: list[dict[str, object]],
) -> None:
    request = completion_request(messages=tool_conversation(native_provider))

    parameters = responses_parameters(request, provider_name="openai")

    assert parameters["input"] == [
        {"type": "message", "role": "user", "content": "Go."},
        *reply_items,
        {"type": "function_call_output", "call_id": "call_1", "output": "Error: Not found."},
    ]
