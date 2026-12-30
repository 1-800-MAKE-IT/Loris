"""``BedrockProvider``: Claude through Amazon Bedrock, on the Mantle or the runtime endpoint.

Contract
--------
``class BedrockProvider(settings: BedrockProviderSettings)`` implements ``ModelProvider``:
- ``__init__`` picks the client class (``AsyncAnthropicBedrockMantle`` for
  ``endpoint: mantle``, ``AsyncAnthropicBedrock`` for ``endpoint: runtime``) and builds it with
  ``aws_region``, ``aws_profile``, ``base_url``, the timeouts and ``max_retries``.
  ``aws_profile`` and ``base_url`` are passed as is: ``None`` leaves the credential chain and
  the endpoint to the SDK's own resolution. Headers from the environment
  are dropped. A construction error of the SDK propagates raw.
- ``provider_name`` is ``"bedrock_mantle"`` or ``"bedrock_runtime"``.
- ``models`` is built from ``settings.models``.
- ``complete`` is ``anthropic_call.complete_with_messages``: Bedrock speaks the same format.
  AWS credential errors, which appear only when a request is signed, become
  ``ModelAuthenticationError`` (``bedrock_errors.py``).
- ``__aenter__`` returns the provider; ``__aexit__`` closes the client.

This module does NOT translate messages, retry (the SDK does) or check the model
(``models.ModelClient`` does).
"""

from typing import Self

from anthropic import AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle

from base_harness.providers.anthropic_call import client_timeout, complete_with_messages
from base_harness.providers.bedrock_errors import translate_bedrock_error
from base_harness.providers.completion import CompletionReply, CompletionRequest
from base_harness.providers.connection_settings import drop_ambient_headers
from base_harness.providers.model_table import ModelTable
from base_harness.providers.provider_settings import BedrockProviderSettings


class BedrockProvider:
    """Serves Claude through Amazon Bedrock, with AWS credentials."""

    def __init__(self, settings: BedrockProviderSettings) -> None:
        self.provider_name = f"bedrock_{settings.endpoint}"
        self.models = ModelTable(settings.models)
        self._cache_lifetime = settings.cache_lifetime

        client_class = (
            AsyncAnthropicBedrockMantle if settings.endpoint == "mantle" else AsyncAnthropicBedrock
        )
        self._client = client_class(
            aws_region=settings.aws_region,
            aws_profile=settings.aws_profile,
            base_url=settings.base_url,
            timeout=client_timeout(settings.timeouts),
            max_retries=settings.max_retries,
        )
        drop_ambient_headers(self._client)

    async def complete(self, request: CompletionRequest) -> CompletionReply:
        """Make one model call."""
        try:
            return await complete_with_messages(
                self._client.messages,
                request,
                provider_name=self.provider_name,
                cache_lifetime=self._cache_lifetime,
            )
        except Exception as error:
            credential_error = translate_bedrock_error(error, provider_name=self.provider_name)
            if credential_error is None:
                raise

            raise credential_error from error

    # ---- Context manager ----

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exception_details: object) -> None:
        await self._client.close()
