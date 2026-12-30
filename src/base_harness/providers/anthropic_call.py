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
- ``APIConnectionError`` (timeouts included) -> ``ModelConnectionError``. Its own cause is
  removed first: the HTTP library's error can quote an API key (a key with a trailing newline
  gives ``Illegal header value b'...'``), and the SDK's message already states the reason;
- ``AssertionError``, the SDK's only sign of a stream without any message (an empty stream, or
  a web page from a proxy) -> ``ModelResponseInvalidError``;
- anything else propagates raw.

This module does NOT build clients, retry (the SDK does) or judge the stop reason.
"""

from typing import Any, cast

from anthropic import APIConnectionError, APIStatusError, Timeout
from anthropic.resources.messages import AsyncMessages

from base_harness.providers.anthropic_replies import completion_reply
from base_harness.providers.anthropic_requests import messages_parameters
from base_harness.providers.completion import CompletionReply, CompletionRequest
from base_harness.providers.connection_settings import TimeoutSettings
from base_harness.providers.sdk_errors import (
    connection_error,
    error_for_status,
    missing_reply_error,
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
            message = await stream.get_final_message()
    except APIStatusError as error:
        raise error_for_status(
            error.status_code, str(error), provider_name=provider_name
        ) from error
    except APIConnectionError as error:
        error.__cause__ = None
        raise connection_error(str(error), provider_name=provider_name) from error
    except AssertionError as error:
        raise missing_reply_error(provider_name=provider_name) from error

    return completion_reply(
        message, provider_name=provider_name, request_identifier=stream.request_id
    )
