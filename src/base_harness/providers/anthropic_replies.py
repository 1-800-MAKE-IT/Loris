"""A reply in the Anthropic Messages format, read into the library's own terms.

Contract
--------
Internal to ``providers``. Public name:
- ``completion_reply(message: Message, *, provider_name, request_identifier)
  -> CompletionReply`` is pure:
  - ``message.native_reply``: every block of the reply as JSON data, exactly as received;
  - ``message.content``: its ``text`` and ``tool_use`` blocks, in order, without empty text.
    Every other block, reasoning included, is only in ``native_reply``. An input that is not an
    object (a local server may send one) stays as text, for the model to correct;
  - ``usage``: the four counts, which this format already reports without overlap; a count the
    server leaves out is 0;
  - ``stop_reason``: ``tool_use`` -> ``TOOL_CALLS``, ``max_tokens`` -> ``TRUNCATED``,
    ``refusal`` -> ``REFUSED``, ``model_context_window_exceeded`` ->
    ``CONTEXT_WINDOW_EXCEEDED``; none at all gives ``None``; any other reason is a finished
    reply, ``COMPLETED``.

This module does NOT raise for a bad stop reason (``models.ModelClient`` does) or call the API.
"""

import json
from typing import Final

from anthropic.types import Message, ToolUseBlock
from anthropic.types import TextBlock as AnthropicTextBlock

from base_harness.providers.completion import CompletionReply
from base_harness.types import (
    AssistantMessage,
    NativeReply,
    StopReason,
    TextBlock,
    TokenUsage,
    ToolCallBlock,
    ToolCallIdentifier,
    ToolName,
)

_STOP_REASONS: Final[dict[str, StopReason]] = {
    "tool_use": StopReason.TOOL_CALLS,
    "max_tokens": StopReason.TRUNCATED,
    "refusal": StopReason.REFUSED,
    "model_context_window_exceeded": StopReason.CONTEXT_WINDOW_EXCEEDED,
}


def completion_reply(
    message: Message, *, provider_name: str, request_identifier: str | None
) -> CompletionReply:
    """Return ``message`` as a neutral reply that also keeps it exactly as received."""
    # ---- The blocks the library reads ----
    content: list[TextBlock | ToolCallBlock] = []

    for block in message.content:
        if isinstance(block, AnthropicTextBlock):
            if block.text:
                content.append(TextBlock(type="text", text=block.text))

        elif isinstance(block, ToolUseBlock):
            arguments: object = block.input  # typed as an object, but never checked by the SDK
            content.append(
                ToolCallBlock(
                    type="tool_call",
                    tool_call_identifier=ToolCallIdentifier(block.id),
                    tool_name=ToolName(block.name),
                    arguments=arguments if isinstance(arguments, dict) else json.dumps(arguments),
                )
            )

    # ---- The exact reply, to send back ----
    native_reply = NativeReply(
        provider_name=provider_name,
        content=[block.model_dump(mode="json", exclude_none=True) for block in message.content],
    )

    # ---- Usage and stop reason ----
    usage = TokenUsage(
        input_tokens=message.usage.input_tokens,
        cache_read_input_tokens=message.usage.cache_read_input_tokens or 0,
        cache_write_input_tokens=message.usage.cache_creation_input_tokens or 0,
        output_tokens=message.usage.output_tokens,
    )
    stop_reason = (
        None
        if message.stop_reason is None
        else _STOP_REASONS.get(message.stop_reason, StopReason.COMPLETED)
    )

    return CompletionReply(
        message=AssistantMessage(role="assistant", content=content, native_reply=native_reply),
        usage=usage,
        stop_reason=stop_reason,
        request_identifier=request_identifier,
    )
