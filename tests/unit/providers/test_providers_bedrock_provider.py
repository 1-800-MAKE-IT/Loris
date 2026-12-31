"""Unit tests for ``BedrockProvider``: the client class per endpoint, and errors.

Contract under test (``providers/bedrock_provider.py``, ``providers/bedrock_errors.py``):
- ``endpoint: mantle`` builds ``AsyncAnthropicBedrockMantle`` and ``endpoint: runtime``
  builds ``AsyncAnthropicBedrock``, each with the settings' region and
  ``aws_profile``, and ``async with`` closes it;
- ``translate_bedrock_error`` turns the SDK's missing-credentials ``RuntimeError`` and
  botocore's errors into ``ModelAuthenticationError``, whose details carry the provider name
  and which never quotes the original text; any other exception gives ``None``;
- ``complete`` raises that translation, and lets any other exception through raw.
The provider's private ``_client`` is the only handle on the built client. No
request is sent: the safety net's fake AWS credentials are enough to build the client.
"""

from collections.abc import Callable
from typing import Literal

import pytest
from anthropic import AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle
from botocore.exceptions import (  # type: ignore[import-untyped]  # untyped
    ClientError,
    CredentialRetrievalError,
)

from base_harness.errors import ModelAuthenticationError
from base_harness.providers import (
    BedrockProviderSettings,
    CompletionRequest,
    ModelEntry,
)
from base_harness.providers.bedrock_errors import translate_bedrock_error
from base_harness.providers.bedrock_provider import BedrockProvider

type Endpoint = Literal["mantle", "runtime"]

# Not the safety net's AWS_REGION, so the assertion proves that the setting is passed.
REGION = "eu-west-2"

# The exact text of the SDK's RuntimeError (anthropic/lib/aws/_auth.py).
CLIENT_MISSING_CREDENTIALS_MESSAGE = "Could not resolve AWS credentials from session"

OPUS = ModelEntry(
    model_identifier="claude-opus-5-5",
    wire_name="global.anthropic.claude-opus-5-5",
    reasoning=True,
    effort_levels=(),
)


def bedrock_settings(
    endpoint: Endpoint = "mantle", *, aws_profile: str | None = None
) -> BedrockProviderSettings:
    return BedrockProviderSettings(
        kind="bedrock",
        aws_region=REGION,
        endpoint=endpoint,
        aws_profile=aws_profile,
        models=(OPUS,),
    )


@pytest.mark.parametrize(
    ("endpoint", "client_class"),
    [("mantle", AsyncAnthropicBedrockMantle), ("runtime", AsyncAnthropicBedrock)],
)
async def test_each_endpoint_builds_its_client_class(
    endpoint: Endpoint, client_class: type[AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock]
) -> None:
    settings = bedrock_settings(endpoint, aws_profile="fake-profile")

    async with BedrockProvider(settings) as provider:
        client = provider._client
        # Neither client class subclasses the other, so isinstance pins the exact class.
        assert isinstance(client, client_class)
        assert (client.aws_region, client.aws_profile) == (REGION, "fake-profile")

    assert client.is_closed()


@pytest.mark.parametrize(
    ("error", "failure_type", "expected_text"),
    [
        (
            RuntimeError(CLIENT_MISSING_CREDENTIALS_MESSAGE),
            "RuntimeError",
            "No AWS credentials were found",
        ),
        (
            ClientError({"Error": {"Code": "ExpiredToken", "Message": "CANARY"}}, "op"),
            "ClientError",
            "ExpiredToken",
        ),
        (
            ClientError({"Error": {"Code": "CANARY secret", "Message": ""}}, "op"),
            "ClientError",
            "unrecognised",
        ),
        (
            CredentialRetrievalError(provider="process", error_msg="CANARY"),
            "CredentialRetrievalError",
            "CredentialRetrievalError",
        ),
    ],
)
def test_each_credential_error_translates_without_its_text(
    error: Exception, failure_type: str, expected_text: str
) -> None:
    translated = translate_bedrock_error(error, provider_name="bedrock_mantle")

    assert isinstance(translated, ModelAuthenticationError)
    assert dict(translated.details) == {
        "provider_name": "bedrock_mantle",
        "failure_type": failure_type,
    }
    assert expected_text in translated.message
    assert "AWS_BEARER_TOKEN_BEDROCK" in str(translated.hint)
    assert "CANARY" not in translated.render()


@pytest.mark.parametrize(
    ("error", "raised_type"),
    [
        (RuntimeError(CLIENT_MISSING_CREDENTIALS_MESSAGE), ModelAuthenticationError),
        (RuntimeError("A bug."), RuntimeError),
        (ValueError("A bug."), ValueError),
    ],
)
async def test_a_call_translates_credential_errors_and_nothing_else(
    completion_request: Callable[..., CompletionRequest],
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    raised_type: type[Exception],
) -> None:
    def failing_stream(*_: object, **__: object) -> None:
        raise error

    monkeypatch.setattr("anthropic.resources.messages.AsyncMessages.stream", failing_stream)

    async with BedrockProvider(bedrock_settings()) as provider:
        with pytest.raises(raised_type) as caught:
            await provider.complete(completion_request())

    assert type(caught.value) is raised_type
