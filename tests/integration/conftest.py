"""The provider settings every integration test uses to reach the fake server.

Contract
--------
- ``provider_settings_for`` -> ``(server, surface=WireSurface.ANTHROPIC, **fields) ->
  ProviderSettings``: valid settings of the provider kind that speaks to ``surface``, with
  the server's address. ``fields`` replace or add any setting, for example ``max_retries`` or
  ``models``.
- By default the table lists three unpriced models, ``claude-opus-5-5``, ``claude-sonnet-5-5``
  and ``claude-haiku-5-5``, which reason and accept every effort level but
  ``max``. On Bedrock their wire
  names start with ``global.anthropic.``, so a test can tell a wire name from a neutral id.
- ``max_retries`` is 0, so a refused request fails at once.

Test modules declare the callable type locally (conftest names cannot be imported). Nothing
here reaches a real host: the root ``conftest.py`` safety net stays in force.
"""

from collections.abc import Callable

import pytest

from base_harness.config import validate_settings
from base_harness.providers import ProviderSettings, ProviderSettingsDocument
from base_harness.testing import FakeModelServer, WireSurface

MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5")
EFFORT_LEVELS = ["low", "medium", "high", "xhigh"]
BEDROCK_WIRE_PREFIX = "global.anthropic."

CONNECTIONS: dict[WireSurface, dict[str, object]] = {
    WireSurface.ANTHROPIC: {
        "kind": "anthropic_messages",
        "name": "anthropic",
        "api_key_environment_variable": "ANTHROPIC_API_KEY",
    },
    WireSurface.BEDROCK_MANTLE: {
        "kind": "bedrock",
        "aws_region": "us-east-1",
        "endpoint": "mantle",
    },
    WireSurface.BEDROCK_RUNTIME: {
        "kind": "bedrock",
        "aws_region": "us-east-1",
        "endpoint": "runtime",
    },
    WireSurface.OPENAI_RESPONSES: {
        "kind": "openai_responses",
        "name": "openai",
        "api_key_environment_variable": "OPENAI_API_KEY",
    },
}


@pytest.fixture
def provider_settings_for() -> Callable[..., ProviderSettings]:
    def settings_for(
        server: FakeModelServer,
        surface: WireSurface = WireSurface.ANTHROPIC,
        **fields: object,
    ) -> ProviderSettings:
        connection = CONNECTIONS[surface]
        prefix = BEDROCK_WIRE_PREFIX if connection["kind"] == "bedrock" else ""
        models = [
            {
                "model_identifier": model,
                "wire_name": prefix + model,
                "reasoning": True,
                "effort_levels": EFFORT_LEVELS,
            }
            for model in MODELS
        ]
        provider = {
            **connection,
            "models": models,
            "base_url": server.base_url_for(surface),
            "max_retries": 0,
            **fields,
        }

        return validate_settings({"provider": provider}, ProviderSettingsDocument).provider

    return settings_for
