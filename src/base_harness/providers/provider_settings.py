"""Provider settings: where models are served, which models, and how to reach them.

Contract
--------
Public names (all ``HarnessSettings``: strict, frozen, unknown keys rejected):
- ``AnthropicMessagesProviderSettings`` (``kind: anthropic_messages``): any server that speaks
  the Anthropic Messages format: Claude, or a local one.
- ``OpenAIResponsesProviderSettings`` (``kind: openai_responses``): OpenAI and DeepSeek.
- ``BedrockProviderSettings`` (``kind: bedrock``): Claude on Amazon Bedrock.
- ``ProviderSettings``: the union of the three, discriminated by ``kind``.
- ``ProviderSettingsDocument``: ``{provider: ProviderSettings}``, the YAML document shape.

Rules:
- Each default is written once, on its field; a field without one has no value that is right
  for everyone.
- No field holds a credential. ``api_key_environment_variable`` names the one variable the
  provider reads; it is always written, and ``None`` means the server needs no key. Bedrock
  uses the AWS credential chain.
- ``name`` appears in events and errors, and marks which provider wrote a stored reply.
- ``models`` holds at least one entry and names each model once.
- ``cache_lifetime`` is how long the prompt cache keeps what a request marks; ``None`` sends no
  markers. The price of a cache write depends on it.
- ``base_url`` is where the key is sent, so it is always written. Only Bedrock's may be
  ``None``: its SDK then takes the address from the AWS region, or from its own variable.

This module does NOT build SDK clients (the providers do) or read files.
"""

from typing import Annotated, Literal

from pydantic import AfterValidator, Field

from base_harness.config import HarnessSettings
from base_harness.providers.connection_settings import EndpointAddress, TimeoutSettings
from base_harness.providers.model_table import ModelEntry

# ---- Shared fields (classic aliases, so Pydantic inlines them) ----


def _require_unique_models(models: tuple[ModelEntry, ...]) -> tuple[ModelEntry, ...]:
    """Reject a table that names one model twice (the message states the rule only)."""
    identifiers = [model.model_identifier for model in models]

    if len(set(identifiers)) != len(identifiers):
        raise ValueError("models must list each model_identifier once.")

    return models


_ProviderName = Annotated[
    str, Field(min_length=1, description="The provider's name in events, errors and history.")
]
_KeyVariable = Annotated[
    str | None,
    Field(description="The environment variable that holds the API key; None: no key needed."),
]
_Models = Annotated[
    tuple[ModelEntry, ...],
    AfterValidator(_require_unique_models),
    Field(min_length=1, description="Every model agents may use at this provider."),
]
_BaseUrl = Annotated[
    EndpointAddress, Field(description="The endpoint address; the key is sent there.")
]
_CacheLifetime = Annotated[
    Literal["5m", "1h"] | None,
    Field(description="How long the prompt cache keeps a prefix; None: no cache markers."),
]
_Timeouts = Annotated[TimeoutSettings, Field(description="The SDK client timeouts.")]
_MaxRetries = Annotated[
    int,
    Field(ge=0, le=10, description="The SDK's retries of rate limits, overloads and outages."),
]


# ---- The Anthropic Messages format ----


class AnthropicMessagesProviderSettings(HarnessSettings):
    """A server that speaks the Anthropic Messages format, reached with an API key."""

    kind: Literal["anthropic_messages"] = Field(description="The provider kind; always written.")
    name: _ProviderName
    api_key_environment_variable: _KeyVariable
    models: _Models
    base_url: _BaseUrl
    cache_lifetime: _CacheLifetime = "5m"
    timeouts: _Timeouts = TimeoutSettings()
    max_retries: _MaxRetries = 2


# ---- The OpenAI Responses format ----


class OpenAIResponsesProviderSettings(HarnessSettings):
    """A server that speaks the OpenAI Responses format, reached with an API key."""

    kind: Literal["openai_responses"] = Field(description="The provider kind; always written.")
    name: _ProviderName
    api_key_environment_variable: _KeyVariable
    models: _Models
    base_url: _BaseUrl
    timeouts: _Timeouts = TimeoutSettings()
    max_retries: _MaxRetries = 2


# ---- Amazon Bedrock ----


class BedrockProviderSettings(HarnessSettings):
    """Claude through Amazon Bedrock, on the Mantle or the bedrock-runtime endpoint."""

    kind: Literal["bedrock"] = Field(description="The provider kind; always written.")
    aws_region: str = Field(
        min_length=1, description="The AWS region; required, never read from AWS_REGION."
    )
    endpoint: Literal["mantle", "runtime"] = Field(
        description="'mantle' (AsyncAnthropicBedrockMantle) or 'runtime' (AsyncAnthropicBedrock).",
    )
    models: _Models
    aws_profile: str | None = Field(
        default=None, min_length=1, description="The AWS profile; None: the default AWS chain."
    )
    base_url: EndpointAddress | None = Field(
        default=None, description="The endpoint address; None: the SDK's, for the region."
    )
    cache_lifetime: _CacheLifetime = "5m"
    timeouts: _Timeouts = TimeoutSettings()
    max_retries: _MaxRetries = 2


# ---- The union and the document ----

ProviderSettings = Annotated[
    AnthropicMessagesProviderSettings | OpenAIResponsesProviderSettings | BedrockProviderSettings,
    Field(discriminator="kind"),
]


class ProviderSettingsDocument(HarnessSettings):
    """The YAML document shape of a provider config file: ``provider: {kind: ..., ...}``."""

    provider: ProviderSettings = Field(description="The provider settings, chosen by kind.")
