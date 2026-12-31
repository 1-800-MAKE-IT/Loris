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
- Only the chosen provider's module is imported, because it brings its vendor's SDK: the SDKs
  together are nearly half of the memory of a program that uses this library.
- There is no default provider: the settings always name their ``kind``.

This module does NOT load settings (the config loaders do).
"""

from typing import assert_never

from base_harness.providers.model_provider import ModelProvider
from base_harness.providers.provider_settings import (
    AnthropicMessagesProviderSettings,
    BedrockProviderSettings,
    OpenAIResponsesProviderSettings,
    ProviderSettings,
)

# ruff: noqa: PLC0415  # The imports inside are the point: see the contract.


def build_model_provider(settings: ProviderSettings) -> ModelProvider:
    """Return the provider for ``settings``; use it with ``async with``."""
    match settings:
        case AnthropicMessagesProviderSettings():
            from base_harness.providers.anthropic_messages_provider import AnthropicMessagesProvider

            return AnthropicMessagesProvider(settings)

        case OpenAIResponsesProviderSettings():
            from base_harness.providers.openai_responses_provider import OpenAIResponsesProvider

            return OpenAIResponsesProvider(settings)

        case BedrockProviderSettings():
            from base_harness.providers.bedrock_provider import BedrockProvider

            return BedrockProvider(settings)

        case _:
            assert_never(settings)
