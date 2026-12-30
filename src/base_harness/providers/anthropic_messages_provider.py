"""``AnthropicMessagesProvider``: any server that speaks the Anthropic Messages format.

Contract
--------
``class AnthropicMessagesProvider(settings: AnthropicMessagesProviderSettings)`` implements
``ModelProvider`` for Claude and local servers:
- ``__init__`` reads the key from the one variable the settings name (``read_api_key``) and
  builds ``AsyncAnthropic`` with it, ``base_url``, the timeouts and ``max_retries``. Nothing
  else comes from the environment: the SDK's own variables are never used.
- ``provider_name`` is ``settings.name``; ``models`` is built from ``settings.models``.
- ``complete`` is ``anthropic_call.complete_with_messages``.
- ``__aenter__`` returns the provider; ``__aexit__`` closes the client.

Errors: ``ModelAuthenticationError`` at once when the variable holds no key.

This module does NOT translate messages, retry (the SDK does) or check the model
(``models.ModelClient`` does).
"""

from typing import Self

from anthropic import AsyncAnthropic

from base_harness.providers.anthropic_call import client_timeout, complete_with_messages
from base_harness.providers.completion import CompletionReply, CompletionRequest
from base_harness.providers.connection_settings import drop_ambient_headers, read_api_key
from base_harness.providers.model_table import ModelTable
from base_harness.providers.provider_settings import AnthropicMessagesProviderSettings


class AnthropicMessagesProvider:
    """Serves models over the Anthropic Messages format, with an API key."""

    def __init__(self, settings: AnthropicMessagesProviderSettings) -> None:
        self.provider_name = settings.name
        self.models = ModelTable(settings.models)
        self._cache_lifetime = settings.cache_lifetime
        self._client = AsyncAnthropic(
            api_key=read_api_key(
                settings.api_key_environment_variable, provider_name=settings.name
            ),
            base_url=settings.base_url,
            timeout=client_timeout(settings.timeouts),
            max_retries=settings.max_retries,
        )
        drop_ambient_headers(self._client)

    async def complete(self, request: CompletionRequest) -> CompletionReply:
        """Make one model call."""
        return await complete_with_messages(
            self._client.messages,
            request,
            provider_name=self.provider_name,
            cache_lifetime=self._cache_lifetime,
        )

    # ---- Context manager ----

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exception_details: object) -> None:
        await self._client.close()
