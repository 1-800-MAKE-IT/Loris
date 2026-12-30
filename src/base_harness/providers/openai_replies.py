"""A reply in the OpenAI Responses format, read into the library's own terms.

Contract
--------
Internal to ``providers``. Public name:
- ``completion_reply(response: Response, *, provider_name, request_identifier)
  -> CompletionReply`` is pure:
  - ``message.native_reply``: every output item as JSON data, as received, reasoning included
    (only fields that are null are left out);
  - ``message.content``: the text parts and the function calls, in order. The calls of a reply
    that was cut off are left out: their arguments may be cut off too;
  - ``usage``: OpenAI counts cached tokens inside ``input_tokens``, so they are taken out: our
    four counts never overlap. A cache count the server leaves out is 0;
  - ``stop_reason``: for a completed response ``REFUSED`` when it holds a refusal part, else
    ``TOOL_CALLS`` when it holds a function call, else ``COMPLETED``; for an incomplete one
    ``TRUNCATED`` (``max_output_tokens``), ``REFUSED`` (``content_filter``) or ``None``.

Errors: ``ModelResponseInvalidError`` for a reply without usage, which could not be charged to
the run budget, and for a function call whose arguments are not a JSON object.

This module does NOT raise for a bad stop reason (``models.ModelClient`` does) or call the API.
"""

import json

from openai.types.responses import (
    Response,
    ResponseFunctionToolCall,
    ResponseOutputMessage,
    ResponseUsage,
)

from base_harness.errors import ModelResponseInvalidError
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

# ---- The whole reply ----


def completion_reply(
    response: Response, *, provider_name: str, request_identifier: str | None
) -> CompletionReply:
    """Return ``response`` as a neutral reply that also keeps it exactly as received."""
    content: list[TextBlock | ToolCallBlock] = []
    is_complete = response.status == "completed"
    is_refused = False

    # ---- The items the library reads ----
    for item in response.output:
        if isinstance(item, ResponseOutputMessage):
            for part in item.content:
                if part.type == "output_text":
                    content.append(TextBlock(type="text", text=part.text))
                else:
                    is_refused = True

        elif isinstance(item, ResponseFunctionToolCall) and is_complete:
            content.append(_tool_call_block(item, provider_name))

    # ---- Why the reply ended ----
    stop_reason: StopReason | None

    if not is_complete:
        stop_reason = _incomplete_stop_reason(response)
    elif is_refused:
        stop_reason = StopReason.REFUSED
    elif any(block["type"] == "tool_call" for block in content):
        stop_reason = StopReason.TOOL_CALLS
    else:
        stop_reason = StopReason.COMPLETED

    # ---- The exact reply, to send back ----
    native_reply = NativeReply(
        provider_name=provider_name,
        content=[item.to_dict(mode="json", exclude_none=True) for item in response.output],
    )

    return CompletionReply(
        message=AssistantMessage(role="assistant", content=content, native_reply=native_reply),
        usage=_token_usage(response.usage, provider_name),
        stop_reason=stop_reason,
        request_identifier=request_identifier,
    )


# ---- Parts of the reply ----


def _tool_call_block(call: ResponseFunctionToolCall, provider_name: str) -> ToolCallBlock:
    """Return one function call as a block, with its arguments parsed."""
    try:
        arguments = json.loads(call.arguments)
    except json.JSONDecodeError:
        arguments = None

    if not isinstance(arguments, dict):
        raise ModelResponseInvalidError(
            f"{provider_name}: the arguments of a call to '{call.name}' are not a JSON object.",
            details={"provider_name": provider_name},
        )

    return ToolCallBlock(
        type="tool_call",
        tool_call_identifier=ToolCallIdentifier(call.call_id),
        tool_name=ToolName(call.name),
        arguments=arguments,
    )


def _incomplete_stop_reason(response: Response) -> StopReason | None:
    """Return why an incomplete response stopped; ``None`` when it was simply cut off."""
    reason = response.incomplete_details.reason if response.incomplete_details else None

    if reason == "max_output_tokens":
        return StopReason.TRUNCATED

    if reason == "content_filter":
        return StopReason.REFUSED

    return None


def _token_usage(usage: ResponseUsage | None, provider_name: str) -> TokenUsage:
    """Return the four counts, with the cached tokens taken out of the input."""
    if usage is None:
        raise ModelResponseInvalidError(
            f"{provider_name}: the reply reported no token usage.",
            details={"provider_name": provider_name},
        )

    # Read as a dict: a server may leave out a count that the SDK's type declares.
    cached = usage.input_tokens_details.to_dict() if usage.input_tokens_details else {}
    cache_read_tokens = int(str(cached.get("cached_tokens") or 0))
    cache_write_tokens = int(str(cached.get("cache_write_tokens") or 0))

    return TokenUsage(
        input_tokens=usage.input_tokens - cache_read_tokens - cache_write_tokens,
        cache_read_input_tokens=cache_read_tokens,
        cache_write_input_tokens=cache_write_tokens,
        output_tokens=usage.output_tokens,
    )
