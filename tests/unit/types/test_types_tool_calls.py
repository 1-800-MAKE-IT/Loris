"""Unit tests for ``base_harness.types.tool_calls``.

Contract under test
-------------------
- ``ToolCall`` is frozen and copies its ``arguments`` into a read-only
  ``ImmutableMapping``, so later changes to the block do not leak in.
- ``tool_calls_in_message`` extracts the ``tool_call`` blocks in order.
- Tool names are wrapped, never validated: an unknown tool must reach the executor, which
  turns it into an error tool result.
"""

import dataclasses

import pytest

from base_harness.types import (
    AssistantMessage,
    ToolCall,
    ToolCallBlock,
    ToolCallIdentifier,
    ToolName,
    tool_calls_in_message,
)


def test_tool_call_is_immutable() -> None:
    raw_arguments: dict[str, object] = {"terms": ["a"]}
    tool_call = ToolCall(ToolCallIdentifier("toolu_1"), ToolName("search"), raw_arguments)

    raw_arguments["terms"] = "changed"

    assert tool_call.arguments == {"terms": ["a"]}
    with pytest.raises(dataclasses.FrozenInstanceError):
        tool_call.tool_name = ToolName("other")  # type: ignore[misc]  # proving immutability
    with pytest.raises(TypeError):
        tool_call.arguments["terms"] = "changed"  # type: ignore[index]  # proving immutability


def test_tool_calls_are_extracted_in_order() -> None:
    first = ToolCallBlock(
        type="tool_call",
        tool_call_identifier=ToolCallIdentifier("call_1"),
        tool_name=ToolName("calculator"),
        arguments={"a": 1},
    )
    second = ToolCallBlock(
        type="tool_call",
        tool_call_identifier=ToolCallIdentifier("call_2"),
        tool_name=ToolName("Not-A-Real-Tool"),
        arguments={},
    )
    message = AssistantMessage(
        role="assistant",
        content=[{"type": "text", "text": "Running two tools."}, first, second],
        native_reply={"provider_name": "anthropic", "content": []},
    )

    assert tool_calls_in_message(message) == (
        ToolCall(ToolCallIdentifier("call_1"), ToolName("calculator"), {"a": 1}),
        ToolCall(ToolCallIdentifier("call_2"), ToolName("Not-A-Real-Tool"), {}),
    )
