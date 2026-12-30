"""Unit tests for ``base_harness.types.messages``.

Contract under test
-------------------
- ``user_text_message`` builds a user message with one text block.
- ``tool_result_block`` builds a ``tool_result`` block with an explicit ``is_error``.
- ``user_tool_results_message`` puts every result in ONE user message, in order, in a new
  content list.
- ``text_of_message`` joins text blocks and skips other blocks.
"""

from base_harness.types import (
    AssistantMessage,
    ToolCallIdentifier,
    ToolName,
    text_of_message,
    tool_result_block,
    user_text_message,
    user_tool_results_message,
)


def test_user_text_message_shape() -> None:
    assert user_text_message("Hello") == {
        "role": "user",
        "content": [{"type": "text", "text": "Hello"}],
    }


def test_tool_results_go_in_one_message_in_order() -> None:
    blocks = [
        tool_result_block(ToolCallIdentifier("call_1"), "one", is_error=False),
        tool_result_block(ToolCallIdentifier("call_2"), "two", is_error=True),
    ]

    message = user_tool_results_message(blocks)

    assert message == {
        "role": "user",
        "content": [
            {
                "type": "tool_result",
                "tool_call_identifier": "call_1",
                "content": "one",
                "is_error": False,
            },
            {
                "type": "tool_result",
                "tool_call_identifier": "call_2",
                "content": "two",
                "is_error": True,
            },
        ],
    }
    assert message["content"] is not blocks


def test_text_of_message_joins_text_blocks_and_skips_others() -> None:
    message = AssistantMessage(
        role="assistant",
        content=[
            {"type": "text", "text": "Checking "},
            {
                "type": "tool_call",
                "tool_call_identifier": ToolCallIdentifier("call_1"),
                "tool_name": ToolName("calculator"),
                "arguments": {},
            },
            {"type": "text", "text": "now."},
        ],
        native_reply={"provider_name": "anthropic", "content": []},
    )

    assert text_of_message(message) == "Checking now."
