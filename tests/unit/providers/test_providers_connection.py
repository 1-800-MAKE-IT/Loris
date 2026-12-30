"""Unit tests for the API key: only the named variable is read, whoever the provider is.

Contract under test (``providers/connection_settings.py`` and the two providers that take a key):
- the key comes from the variable the settings name, and from no other: the SDKs' own
  variables are set to a canary here, and it must not reach the client;
- ``None`` means no key is needed: the client gets a placeholder, never a key it found by
  itself;
- a variable that is unset, empty or holds a character no key has raises
  ``ModelAuthenticationError`` naming the variable, and never quotes the key.
The provider's private ``_client`` is the only handle on the built SDK client. No request is
sent; what a request carries is in ``test_providers_fake_server_round_trip.py``.
"""

import traceback

import pytest

from base_harness.config import validate_settings
from base_harness.errors import ModelAuthenticationError
from base_harness.providers import ProviderSettingsDocument, build_model_provider
from base_harness.providers.connection_settings import KEYLESS_PLACEHOLDER

KINDS = ["anthropic_messages", "openai_responses"]


async def key_of_client(kind: str, variable: str | None) -> object:
    """Build the provider and return the key its SDK client holds."""
    provider = {
        "kind": kind,
        "name": "deepseek",
        "base_url": "http://127.0.0.1:9",
        "api_key_environment_variable": variable,
        "models": [
            {
                "model_identifier": "deepseek-flash",
                "wire_name": "deepseek-flash",
                "reasoning": True,
                "effort_levels": [],
            }
        ],
    }
    settings = validate_settings({"provider": provider}, ProviderSettingsDocument).provider

    async with build_model_provider(settings) as built:
        client: object = built._client  # type: ignore[attr-defined]  # the only handle

    return client.api_key  # type: ignore[attr-defined]  # both SDK clients have it


@pytest.fixture(autouse=True)
def another_companys_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "canary")
    monkeypatch.setenv("OPENAI_API_KEY", "canary")


@pytest.mark.parametrize("kind", KINDS)
async def test_only_the_named_variable_is_read(kind: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fake-deepseek-key")

    assert await key_of_client(kind, "DEEPSEEK_API_KEY") == "fake-deepseek-key"
    assert await key_of_client(kind, None) == KEYLESS_PLACEHOLDER


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(
    "value",
    [None, "", "sk-CANARY\n", "sk-CANARY\u201d", "sk-CANARY "],
    ids=["unset", "empty", "line_break", "curly_quote", "space"],
)
async def test_a_missing_or_malformed_key_names_its_variable(
    kind: str, value: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    if value is not None:
        monkeypatch.setenv("DEEPSEEK_API_KEY", value)

    with pytest.raises(ModelAuthenticationError, match="DEEPSEEK_API_KEY") as caught:
        await key_of_client(kind, "DEEPSEEK_API_KEY")

    assert "CANARY" not in "".join(traceback.format_exception(caught.value))
