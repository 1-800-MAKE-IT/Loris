"""One streamed call in the Anthropic Messages format, for every provider that speaks it.

Contract
--------
Internal to ``providers``. Public names:
- ``client_timeout(settings: TimeoutSettings) -> anthropic.Timeout``: the SDK clients'
  ``timeout`` argument.
- ``async complete_with_messages(messages: AsyncMessages, request: CompletionRequest, *,
  provider_name, cache_lifetime) -> CompletionReply``: builds the parameters
  (``anthropic_requests.py``), streams them through the client's ``messages`` resource and
  reads the final message (``anthropic_replies.py``).

Errors, raised ``from`` the SDK's:
- ``APIStatusError`` -> ``sdk_errors.error_for_status`` of its status;
- ``APIConnectionError`` (timeouts included) -> ``ModelConnectionError``. The HTTP
  library's error beneath it is removed first: it can quote a Bedrock API key, which the SDK
  reads by itself (a trailing newline gives ``Illegal header value b'...'``), and the SDK's
  message already states the reason;
- ``AssertionError``, the SDK's only sign of a stream without any message (an empty stream, or
  a web page from a proxy) -> ``ModelResponseInvalidError``;
- ``ValueError`` while the stream is read, the SDK's sign of arguments or events that are not
  JSON -> ``ModelResponseInvalidError``. The SDK drops the reply, so its usage is unknown;
- anything else propagates raw.

This module does NOT build clients, retry (the SDK does) or judge the stop reason.
"""

from collections.abc import Callable
from typing import Any, cast

from anthropic import APIConnectionError, APIStatusError, Timeout
from anthropic.lib.streaming import AsyncMessageStream
from anthropic.resources.messages import AsyncMessages
from anthropic.types import Message

from base_harness.providers.anthropic_replies import completion_reply
from base_harness.providers.anthropic_requests import messages_parameters
from base_harness.providers.completion import CompletionReply, CompletionRequest
from base_harness.providers.connection_settings import TimeoutSettings
from base_harness.providers.sdk_errors import (
    connection_error,
    error_for_status,
    missing_reply_error,
    unreadable_reply_error,
)

# ---- Client arguments ----


def client_timeout(settings: TimeoutSettings) -> Timeout:
    """Return ``settings`` as the SDK clients' ``timeout`` argument."""
    return Timeout(settings.request_timeout_seconds, connect=settings.connect_timeout_seconds)


# ---- The call ----


async def complete_with_messages(
    messages: AsyncMessages,
    request: CompletionRequest,
    *,
    provider_name: str,
    cache_lifetime: str | None,
) -> CompletionReply:
    """Make one streamed call through ``messages`` and return its reply."""
    parameters = messages_parameters(
        request, provider_name=provider_name, cache_lifetime=cache_lifetime
    )

    try:
        async with messages.stream(**cast(dict[str, Any], parameters)) as stream:
            message = await _final_message(stream, provider_name, request.on_text)
    except APIStatusError as error:
        raise error_for_status(
            error.status_code, str(error), provider_name=provider_name
        ) from error
    except APIConnectionError as error:
        error.__cause__ = error.__context__ = None
        raise connection_error(str(error), provider_name=provider_name) from error
    except AssertionError as error:
        raise missing_reply_error(provider_name=provider_name) from error

    return completion_reply(
        message, provider_name=provider_name, request_identifier=stream.request_id
    )


async def _final_message(
    stream: AsyncMessageStream[None], provider_name: str, on_text: Callable[[str], None] | None
) -> Message:
    """Read ``stream`` to its end, passing on its text, and return the whole message."""
    try:
        if on_text is not None:
            async for text in stream.text_stream:
                on_text(text)

        return await stream.get_final_message()
    except ValueError as error:
        raise unreadable_reply_error(provider_name=provider_name) from error
