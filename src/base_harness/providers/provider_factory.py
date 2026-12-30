"""``build_model_provider``: the one place that turns provider settings into a provider.

Contract
--------
Public name:
- ``build_model_provider(settings: ProviderSettings) -> ModelProvider``: a ``match`` on
  the settings' ``kind`` (through its settings class, so the type checker proves every
  kind is handled):
  - ``AnthropicMessagesProviderSettings`` gives ``AnthropicMessagesProvider``;
  - ``OpenAIResponsesProviderSettings`` gives ``OpenAIResponsesProvider``;
  - ``BedrockProviderSettings`` gives ``BedrockProvider``.
  The provider builds its SDK client in its constructor. The caller uses it with
  ``async with``, which closes the client at the end of the block (typically a
  composition root).

Invariants:
- Building a provider sends no request.
- There is no default provider: the settings always name their ``kind``.

This module does NOT load settings (the config loaders do).
"""

from typing import assert_never

from base_harness.providers.anthropic_messages_provider import AnthropicMessagesProvider
from base_harness.providers.bedrock_provider import BedrockProvider
from base_harness.providers.model_provider import ModelProvider
from base_harness.providers.openai_responses_provider import OpenAIResponsesProvider
from base_harness.providers.provider_settings import (
    AnthropicMessagesProviderSettings,
    BedrockProviderSettings,
    OpenAIResponsesProviderSettings,
    ProviderSettings,
)


def build_model_provider(settings: ProviderSettings) -> ModelProvider:
    """Return the provider for ``settings``; use it with ``async with``."""
    match settings:
        case AnthropicMessagesProviderSettings():
            return AnthropicMessagesProvider(settings)

        case OpenAIResponsesProviderSettings():
            return OpenAIResponsesProvider(settings)

        case BedrockProviderSettings():
            return BedrockProvider(settings)

        case _:
            assert_never(settings)
