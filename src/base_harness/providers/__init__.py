"""Providers: where models are served, and the translation to and from each wire format.

Contract
--------
A provider takes one neutral request and returns one neutral reply. It is the only package of
the library that imports a vendor's SDK, and no SDK type or exception leaves it.

This package re-exports exactly, from its modules:
- ``model_provider.py``: ``ModelProvider``, the protocol; ``completion.py``:
  ``CompletionRequest`` and ``CompletionReply``, what crosses it;
- ``model_table.py``: ``ModelEntry``, ``ModelPrice`` and ``ModelTable``;
- ``connection_settings.py``: ``TimeoutSettings``;
- ``provider_settings.py``: ``AnthropicMessagesProviderSettings``,
  ``OpenAIResponsesProviderSettings``, ``BedrockProviderSettings``, ``ProviderSettings`` and
  ``ProviderSettingsDocument``;
- ``anthropic_messages_provider.py``, ``openai_responses_provider.py``, ``bedrock_provider.py``:
  ``AnthropicMessagesProvider``, ``OpenAIResponsesProvider`` and ``BedrockProvider``;
- ``provider_factory.py``: ``build_model_provider``.

Internal: ``anthropic_requests.py``, ``anthropic_replies.py`` and ``anthropic_call.py`` (the
Anthropic Messages format), ``openai_requests.py`` and ``openai_replies.py`` (the OpenAI
Responses format), ``sdk_errors.py`` and ``bedrock_errors.py``.

Layer 2: it imports ``errors``, ``types``, ``config``, ``pydantic``, ``anthropic``, ``openai``
and ``botocore``.
"""

from base_harness.providers.anthropic_messages_provider import AnthropicMessagesProvider
from base_harness.providers.bedrock_provider import BedrockProvider
from base_harness.providers.completion import CompletionReply, CompletionRequest
from base_harness.providers.connection_settings import TimeoutSettings
from base_harness.providers.model_provider import ModelProvider
from base_harness.providers.model_table import ModelEntry, ModelPrice, ModelTable
from base_harness.providers.openai_responses_provider import OpenAIResponsesProvider
from base_harness.providers.provider_factory import build_model_provider
from base_harness.providers.provider_settings import (
    AnthropicMessagesProviderSettings,
    BedrockProviderSettings,
    OpenAIResponsesProviderSettings,
    ProviderSettings,
    ProviderSettingsDocument,
)

__all__ = [
    "AnthropicMessagesProvider",
    "AnthropicMessagesProviderSettings",
    "BedrockProvider",
    "BedrockProviderSettings",
    "CompletionReply",
    "CompletionRequest",
    "ModelEntry",
    "ModelPrice",
    "ModelProvider",
    "ModelTable",
    "OpenAIResponsesProvider",
    "OpenAIResponsesProviderSettings",
    "ProviderSettings",
    "ProviderSettingsDocument",
    "TimeoutSettings",
    "build_model_provider",
]
