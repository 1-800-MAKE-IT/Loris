"""One conversation that every wire format must be able to write, and a request that holds it.

Contract
--------
- ``completion_request`` -> ``(**fields) -> CompletionRequest``: a minimal request (a model
  that does not reason, no effort, tools or schema) with any field replaced.
- ``tool_conversation`` -> ``(native_provider) -> tuple[ConversationMessage, ...]``: a task, an
  assistant message holding text and a tool call whose exact reply was written by
  ``native_provider``, and a failed tool result.
"""

from collections.abc import Callable

import pytest

from base_harness.providers import CompletionRequest, ModelEntry
from base_harness.types import (
    AssistantMessage,
    ConversationMessage,
    EffortLevel,
    ToolCallIdentifier,
    ToolName,
    tool_result_block,
    user_text_message,
    user_tool_results_message,
)

CALL = ToolCallIdentifier("call_1")


@pytest.fixture
def completion_request() -> Callable[..., CompletionRequest]:
    def request_with(**fields: object) -> CompletionRequest:
        model = ModelEntry(
            model_identifier="neutral-id",
            wire_name="wire.name",
            reasoning=bool(fields.pop("reasoning", False)),
            effort_levels=(EffortLevel.HIGH,),
        )
        defaults: dict[str, object] = {
            "model": model,
            "max_tokens": 512,
            "effort": None,
            "system_prompt": "You plan the work.",
            "messages": (user_text_message("Plan the report."),),
            "tools": (),
            "output_schema": None,
        }

        return CompletionRequest(**{**defaults, **fields})  # type: ignore[arg-type]  # test data

    return request_with


@pytest.fixture
def tool_conversation() -> Callable[[str], tuple[ConversationMessage, ...]]:
    def conversation(native_provider: str) -> tuple[ConversationMessage, ...]:
        reply = AssistantMessage(
            role="assistant",
            content=[
                {"type": "text", "text": "Looking."},
                {
                    "type": "tool_call",
                    "tool_call_identifier": CALL,
                    "tool_name": ToolName("lookup"),
                    "arguments": {"term": "café"},
                },
            ],
            native_reply={"provider_name": native_provider, "content": [{"exact": "reply"}]},
        )
        result = tool_result_block(CALL, "Not found.", is_error=True)

        return (user_text_message("Go."), reply, user_tool_results_message([result]))

    return conversation
