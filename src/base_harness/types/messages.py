"""The library's own conversation messages: plain dicts that belong to no model vendor.

Contract
--------
Public names, all TypedDicts unless said otherwise:
- ``TextBlock``: ``{type: "text", text}``.
- ``ToolCallBlock``: ``{type: "tool_call", tool_call_identifier, tool_name, arguments}``.
  ``arguments`` is the JSON object the model wrote or, when what it wrote is not one, that text
  itself, so the mistake can go back to the model.
- ``ToolResultBlock``: ``{type: "tool_result", tool_call_identifier, content, is_error}``.
- ``NativeReply``: ``{provider_name, content}``: a provider's reply exactly as it was received,
  as JSON data. Only the provider of that name reads it, to send it back unchanged; that keeps
  the model's reasoning and the prompt cache.
- ``UserMessage``: role ``user``; its content holds text and tool result blocks.
- ``AssistantMessage``: role ``assistant``; its content holds text and tool call blocks, beside
  the ``native_reply`` they were read from.
- ``ConversationMessage``: ``UserMessage | AssistantMessage``.
- ``user_text_message(text) -> UserMessage``: a user message with one text block.
- ``tool_result_block(tool_call_identifier, content, *, is_error) -> ToolResultBlock``.
- ``user_tool_results_message(blocks) -> UserMessage``: all the tool results of one assistant
  message in ONE user message, in the given order.
- ``text_of_message(message) -> str``: the message's text blocks joined with no separator.

Invariants:
- Messages are plain JSON data, so every checkpointer can store them.
- History is append-only, so there is no helper that changes a message.
- The model's reasoning is never a block: it is only inside ``native_reply``.

This module does NOT validate message order or roles, and does NOT translate to or from a
vendor's format; the providers do.
"""

from collections.abc import Sequence
from typing import Literal, TypedDict

from base_harness.types.identifiers import ToolCallIdentifier, ToolName

# ---- Blocks ----


class TextBlock(TypedDict):
    """Text written by the user or the model."""

    type: Literal["text"]
    text: str


class ToolCallBlock(TypedDict):
    """One tool call requested by the model."""

    type: Literal["tool_call"]
    tool_call_identifier: ToolCallIdentifier
    tool_name: ToolName
    arguments: dict[str, object] | str


class ToolResultBlock(TypedDict):
    """The answer to one tool call."""

    type: Literal["tool_result"]
    tool_call_identifier: ToolCallIdentifier
    content: str
    is_error: bool


# ---- Messages ----


class NativeReply(TypedDict):
    """A provider's reply exactly as received; only that provider reads it."""

    provider_name: str
    content: list[dict[str, object]]


class UserMessage(TypedDict):
    """A task, a reminder, or the results of the last tool calls."""

    role: Literal["user"]
    content: list[TextBlock | ToolResultBlock]


class AssistantMessage(TypedDict):
    """One reply of the model."""

    role: Literal["assistant"]
    content: list[TextBlock | ToolCallBlock]
    native_reply: NativeReply


ConversationMessage = UserMessage | AssistantMessage


# ---- Constructors ----


def user_text_message(text: str) -> UserMessage:
    """Return a user message holding one text block."""
    return UserMessage(role="user", content=[TextBlock(type="text", text=text)])


def tool_result_block(
    tool_call_identifier: ToolCallIdentifier,
    content: str,
    *,
    is_error: bool,
) -> ToolResultBlock:
    """Return the block answering the tool call ``tool_call_identifier``."""
    return ToolResultBlock(
        type="tool_result",
        tool_call_identifier=tool_call_identifier,
        content=content,
        is_error=is_error,
    )


def user_tool_results_message(blocks: Sequence[ToolResultBlock]) -> UserMessage:
    """Return one user message holding every tool result, in the given order."""
    return UserMessage(role="user", content=list(blocks))


# ---- Readers ----


def text_of_message(message: ConversationMessage) -> str:
    """Return the text blocks of ``message``, joined with no separator."""
    return "".join(block["text"] for block in message["content"] if block["type"] == "text")
