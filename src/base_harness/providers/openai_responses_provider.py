"""``OpenAIResponsesProvider``: OpenAI and DeepSeek, over the Responses format.

Contract
--------
``class OpenAIResponsesProvider(settings: OpenAIResponsesProviderSettings)`` implements
``ModelProvider``:
- ``__init__`` reads the key from the one variable the settings name (``read_api_key``) and
  builds ``AsyncOpenAI`` with it, ``base_url``, the timeouts and ``max_retries``. Nothing
  else comes from the environment: the SDK's own variables are never used.
- ``provider_name`` is ``settings.name``; ``models`` is built from ``settings.models``.
- ``complete`` streams the call. The last event of a stream (``response.completed`` or
  ``response.incomplete``) holds the whole reply, read by ``openai_replies.py``.
- ``__aenter__`` returns the provider; ``__aexit__`` closes the client.

Errors, raised ``from`` the SDK's when there is one:
- ``APIStatusError`` -> ``sdk_errors.error_for_status`` of its status;
- ``APIConnectionError`` (timeouts included) -> ``ModelConnectionError``;
- any other ``APIError``, or an ``error`` event, is a failure inside the stream ->
  ``ModelOverloadedError``;
- a ``response.failed`` event -> ``ModelRateLimitError`` or ``ModelOverloadedError`` by its code,
  else ``ModelRequestInvalidError``;
- a stream without a final event, or one that is not JSON (the SDK's ``ValueError``) ->
  ``ModelResponseInvalidError``.

This module does NOT retry (the SDK does) or check the model (``models.ModelClient`` does).
"""

from collections.abc import Callable
from http import HTTPStatus
from typing import Any, Final, Self, cast

from openai import APIConnectionError, APIError, APIStatusError, AsyncOpenAI, AsyncStream, Timeout
from openai.types.responses import (
    Response,
    ResponseCompletedEvent,
    ResponseErrorEvent,
    ResponseFailedEvent,
    ResponseIncompleteEvent,
    ResponseStreamEvent,
    ResponseTextDeltaEvent,
)

from base_harness.providers.completion import CompletionReply, CompletionRequest
from base_harness.providers.connection_settings import drop_ambient_headers, read_api_key
from base_harness.providers.model_table import ModelTable
from base_harness.providers.openai_replies import completion_reply
from base_harness.providers.openai_requests import responses_parameters
from base_harness.providers.provider_settings import OpenAIResponsesProviderSettings
from base_harness.providers.sdk_errors import (
    connection_error,
    error_for_status,
    missing_reply_error,
    unreadable_reply_error,
)

# The HTTP status that a failed response's code stands for; any other code blames the request.
_FAILURE_STATUSES: Final[dict[str, int]] = {
    "server_error": HTTPStatus.INTERNAL_SERVER_ERROR,
    "rate_limit_exceeded": HTTPStatus.TOO_MANY_REQUESTS,
}


class OpenAIResponsesProvider:
    """Serves models over the OpenAI Responses format, with an API key."""

    def __init__(self, settings: OpenAIResponsesProviderSettings) -> None:
        self.provider_name = settings.name
        self.models = ModelTable(settings.models)
        self._client = AsyncOpenAI(
            api_key=read_api_key(
                settings.api_key_environment_variable, provider_name=settings.name
            ),
            base_url=settings.base_url,
            timeout=Timeout(
                settings.timeouts.request_timeout_seconds,
                connect=settings.timeouts.connect_timeout_seconds,
            ),
            max_retries=settings.max_retries,
        )
        drop_ambient_headers(self._client)

        # The SDK fills these from the environment when they are not given.
        self._client.organization = None
        self._client.project = None

    # ---- The call ----

    async def complete(self, request: CompletionRequest) -> CompletionReply:
        """Make one model call."""
        parameters = responses_parameters(request, provider_name=self.provider_name)

        try:
            stream = cast(
                AsyncStream[ResponseStreamEvent],
                await self._client.responses.create(
                    **cast(dict[str, Any], parameters), stream=True
                ),
            )
            async with stream:
                try:
                    response = await self._final_response(stream, request.on_text)
                except ValueError as error:
                    raise unreadable_reply_error(provider_name=self.provider_name) from error
        except APIStatusError as error:
            raise error_for_status(
                error.status_code, str(error), provider_name=self.provider_name
            ) from error
        except APIConnectionError as error:
            raise connection_error(str(error), provider_name=self.provider_name) from error
        except APIError as error:
            raise self._stream_failure(str(error)) from error

        return completion_reply(
            response,
            provider_name=self.provider_name,
            request_identifier=stream.response.headers.get("x-request-id"),
        )

    async def _final_response(
        self, stream: AsyncStream[ResponseStreamEvent], on_text: Callable[[str], None] | None
    ) -> Response:
        """Read ``stream`` to its final event, passing on its text, and return the whole reply."""
        async for event in stream:
            if isinstance(event, ResponseTextDeltaEvent) and on_text is not None:
                on_text(event.delta)

            if isinstance(event, ResponseCompletedEvent | ResponseIncompleteEvent):
                return event.response

            if isinstance(event, ResponseFailedEvent):
                failure = event.response.error
                code = failure.code if failure else "server_error"
                raise error_for_status(
                    _FAILURE_STATUSES.get(code, HTTPStatus.BAD_REQUEST),
                    failure.message if failure else "The response failed.",
                    provider_name=self.provider_name,
                )

            if isinstance(event, ResponseErrorEvent):
                raise self._stream_failure(event.message)

        raise missing_reply_error(provider_name=self.provider_name)

    def _stream_failure(self, message: str) -> Exception:
        """Return the error for a failure inside a stream that began well."""
        return error_for_status(HTTPStatus.OK, message, provider_name=self.provider_name)

    # ---- Context manager ----

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exception_details: object) -> None:
        await self._client.close()
