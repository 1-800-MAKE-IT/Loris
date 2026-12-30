"""Integration: each provider makes one call against ``FakeModelServer``, with the real SDK.

Contract under test (``providers``, end to end):
- ``build_model_provider`` turns validated settings into a provider of the right kind, used
  with ``async with``;
- on each surface one ``complete`` streams a request that carries the wire name of the model
  and the expected authorization: Bearer for an API key, SigV4 scoped to the region and to
  ``bedrock-mantle`` or ``bedrock``, or a Bedrock bearer key, which the provider lets the SDK
  use instead of SigV4;
- the SDK client was built with the settings' ``max_retries`` and timeouts;
- an SDK error becomes the catalogue error of its status.
Credentials are the safety net's fake ones; every client targets 127.0.0.1 only.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, cast

import pytest
from anthropic import Timeout

from base_harness.errors import ModelRequestInvalidError
from base_harness.providers import CompletionRequest, ProviderSettings, build_model_provider
from base_harness.testing import (
    FakeModelServer,
    ScriptedPolicy,
    WireSurface,
    invalid_request,
    text_reply,
)
from base_harness.types import text_of_message, user_text_message

# Differs from the SDK's own default (2), so the assertion proves it was passed.
MAX_RETRIES = 4
# Not the safety net's AWS_REGION, so the signature proves the setting is used.
REGION = "eu-west-2"

type SettingsFactory = Callable[..., ProviderSettings]


@dataclass(frozen=True, slots=True)
class SurfaceCase:
    surface: WireSurface
    wire_model: str
    authorization_start: str
    signed_scope: str = ""
    bearer_variable: str | None = None


CASES = [
    SurfaceCase(WireSurface.ANTHROPIC, "claude-opus-5-5", "Bearer"),
    SurfaceCase(
        WireSurface.BEDROCK_MANTLE,
        "global.anthropic.claude-opus-5-5",
        "AWS4-HMAC-SHA256",
        f"/{REGION}/bedrock-mantle/",
    ),
    SurfaceCase(
        WireSurface.BEDROCK_RUNTIME,
        "global.anthropic.claude-opus-5-5",
        "AWS4-HMAC-SHA256",
        f"/{REGION}/bedrock/",
    ),
    SurfaceCase(
        WireSurface.BEDROCK_MANTLE,
        "global.anthropic.claude-opus-5-5",
        "Bearer",
        bearer_variable="AWS_BEARER_TOKEN_BEDROCK",
    ),
    SurfaceCase(WireSurface.OPENAI_RESPONSES, "claude-opus-5-5", "Bearer"),
]


def request_for(settings: ProviderSettings) -> CompletionRequest:
    return CompletionRequest(
        model=settings.models[0],
        max_tokens=64,
        effort=None,
        system_prompt="You answer briefly.",
        messages=(user_text_message("Hello"),),
        tools=(),
        output_schema=None,
    )


@pytest.mark.parametrize(
    "case",
    CASES,
    ids=["anthropic", "bedrock_mantle", "bedrock_runtime", "bedrock_mantle_bearer_key", "openai"],
)
async def test_one_call_through_each_provider(
    provider_settings_for: SettingsFactory, case: SurfaceCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    if case.bearer_variable is not None:
        monkeypatch.setenv(case.bearer_variable, "fake-bedrock-api-key")

    is_bedrock = case.surface.startswith("bedrock")
    region = {"aws_region": REGION} if is_bedrock else {}

    with FakeModelServer(ScriptedPolicy([text_reply("Hi.")])) as server:
        settings = provider_settings_for(server, case.surface, max_retries=MAX_RETRIES, **region)

        async with build_model_provider(settings) as provider:
            pieces: list[str] = []
            request = replace(request_for(settings), on_text=pieces.append)
            reply = await provider.complete(request)
            client = cast(Any, provider)._client  # the only handle on the SDK client

    server.journal.assert_no_failures()

    assert (client.max_retries, client.timeout) == (MAX_RETRIES, Timeout(600.0, connect=10.0))
    assert text_of_message(reply.message) == "".join(pieces) == "Hi."

    [record] = server.journal.requests
    authorization = record.headers["authorization"]
    assert (record.surface, record.model_identifier) == (case.surface, case.wire_model)
    assert record.streaming
    assert authorization.startswith(f"{case.authorization_start} ")
    assert case.signed_scope in authorization


@pytest.mark.parametrize("surface", list(WireSurface))
async def test_nothing_else_from_the_environment_is_sent(
    provider_settings_for: SettingsFactory, surface: WireSurface, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("ANTHROPIC_CUSTOM_HEADERS", "OPENAI_CUSTOM_HEADERS"):
        monkeypatch.setenv(name, "Authorization: Bearer canary\nX-Gateway-Key: canary")
    for name in ("ANTHROPIC_AUTH_TOKEN", "OPENAI_ORG_ID", "OPENAI_PROJECT_ID", "OPENAI_ADMIN_KEY"):
        monkeypatch.setenv(name, "canary")

    with FakeModelServer(ScriptedPolicy([text_reply("Hi.")])) as server:
        settings = provider_settings_for(server, surface)

        async with build_model_provider(settings) as provider:
            await provider.complete(request_for(settings))

    [record] = server.journal.requests
    assert "canary" not in str(record.headers)


@pytest.mark.parametrize("surface", [WireSurface.ANTHROPIC, WireSurface.OPENAI_RESPONSES])
async def test_an_sdk_error_becomes_the_error_of_its_status(
    provider_settings_for: SettingsFactory, surface: WireSurface
) -> None:
    with FakeModelServer(ScriptedPolicy([invalid_request("Bad field.")])) as server:
        settings = provider_settings_for(server, surface)

        async with build_model_provider(settings) as provider:
            with pytest.raises(ModelRequestInvalidError, match=r"(anthropic|openai): .*Bad field"):
                await provider.complete(request_for(settings))
