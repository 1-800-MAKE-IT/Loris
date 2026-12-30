"""Unit tests for the provider settings validators and the ``provider:`` document shape.

Contract under test (``providers/provider_settings.py``):
- the discriminator: the document picks the settings class by ``kind`` and rejects a
  missing or unknown one;
- ``base_url`` must be an http(s) URL with a host, a valid port if any, no query or
  fragment and no whitespace or non-printable character, and the error never echoes it;
- every provider kind applies that rule, bounds ``max_retries`` and rejects a model table that
  is empty or names a model twice;
- a key variable must be written, even when it is null, and so must the address its key is
  sent to.
Data goes through ``config.validate_settings``, the pipeline every YAML file uses; a
rejected value raises the raw ``pydantic.ValidationError``.
"""

import pytest
from pydantic import BaseModel, ValidationError

from base_harness.config import validate_settings
from base_harness.providers import (
    AnthropicMessagesProviderSettings,
    BedrockProviderSettings,
    OpenAIResponsesProviderSettings,
    ProviderSettingsDocument,
)

MODEL: dict[str, object] = {
    "model_identifier": "some-model-1",
    "wire_name": "some-model:1",
    "reasoning": False,
    "effort_levels": [],
}
KEYED: dict[str, object] = {
    "name": "local",
    "api_key_environment_variable": None,
    "models": [MODEL],
    "base_url": "http://localhost:11434",
}
ANTHROPIC_REQUIRED: dict[str, object] = {"kind": "anthropic_messages", **KEYED}
OPENAI_REQUIRED: dict[str, object] = {"kind": "openai_responses", **KEYED}
BEDROCK_REQUIRED: dict[str, object] = {
    "kind": "bedrock",
    "aws_region": "us-east-1",
    "endpoint": "mantle",
    "models": [MODEL],
}
EVERY_KIND = pytest.mark.parametrize(
    "kind_fields", [ANTHROPIC_REQUIRED, OPENAI_REQUIRED, BEDROCK_REQUIRED]
)


def validated_provider(provider: dict[str, object]) -> object:
    document = validate_settings({"provider": provider}, ProviderSettingsDocument)

    return document.provider


def rejected_field_paths(provider: dict[str, object]) -> str:
    with pytest.raises(ValidationError) as raised:
        validated_provider(provider)

    return ".".join(str(part) for part in raised.value.errors()[0]["loc"])


# ---- The discriminator ----


@pytest.mark.parametrize(
    ("provider", "settings_type"),
    [
        (ANTHROPIC_REQUIRED, AnthropicMessagesProviderSettings),
        (OPENAI_REQUIRED, OpenAIResponsesProviderSettings),
        (BEDROCK_REQUIRED, BedrockProviderSettings),
    ],
)
def test_the_document_picks_the_settings_class_by_kind(
    provider: dict[str, object], settings_type: type[BaseModel]
) -> None:
    assert type(validated_provider(provider)) is settings_type


@pytest.mark.parametrize("provider", [KEYED, {**KEYED, "kind": "openai"}])
def test_a_missing_or_unknown_kind_is_rejected(provider: dict[str, object]) -> None:
    assert rejected_field_paths(provider).startswith("provider")


# ---- Base URL ----


@pytest.mark.parametrize(
    "base_url", ["http://127.0.0.1:8080", "https://bedrock-mantle.example.com/anthropic"]
)
@EVERY_KIND
def test_an_http_base_url_with_a_host_is_accepted(
    base_url: str, kind_fields: dict[str, object]
) -> None:
    settings = validated_provider({**kind_fields, "base_url": base_url})

    assert getattr(settings, "base_url", None) == base_url


@pytest.mark.parametrize(
    "base_url",
    [
        "ftp://secret-host",
        "secret-host:8080",
        "http://",
        "http://secret-host/?key=secret",
        "http://secret-host/#secret",
        "http://secret-host/api?",
        "http://[::secret",
        "http://secret-host:port/",
        "http://secret-host:99999/",
        "http://secret host/",
        "http://secret-host/\x7f",
    ],
)
def test_a_malformed_base_url_is_rejected_without_echoing_it(base_url: str) -> None:
    with pytest.raises(ValidationError) as raised:
        validated_provider({**ANTHROPIC_REQUIRED, "base_url": base_url})

    assert "base_url" in raised.value.errors()[0]["loc"]
    assert "secret" not in str(raised.value)


# ---- Rules every kind shares ----


@EVERY_KIND
@pytest.mark.parametrize(
    ("field", "value"),
    [("base_url", "ftp://host"), ("models", [MODEL, MODEL]), ("models", []), ("max_retries", 11)],
)
def test_every_kind_applies_each_shared_rule(
    field: str, value: object, kind_fields: dict[str, object]
) -> None:
    assert field in rejected_field_paths({**kind_fields, field: value})


@pytest.mark.parametrize("kind_fields", [ANTHROPIC_REQUIRED, OPENAI_REQUIRED])
@pytest.mark.parametrize("field", ["api_key_environment_variable", "base_url"])
def test_the_key_variable_and_its_address_must_be_written(
    field: str, kind_fields: dict[str, object]
) -> None:
    without_field = {name: value for name, value in kind_fields.items() if name != field}

    assert field in rejected_field_paths(without_field)
