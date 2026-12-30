"""Integration: the root ``conftest.py`` safety net is applied, and its tripwire holds.

Contract under test
-------------------
- The real SDK client of every surface, built without ``base_url``, aims at
  ``http://127.0.0.1:9`` and its request fails with the SDK's ``APIConnectionError``
  (nothing listens there): a test that forgets ``base_url`` never reaches a real host.

The endpoint comes from the environment variables the safety net sets, one per surface, so
this also proves that the whole test session runs inside it.
"""

import anthropic
import openai
import pytest
from anthropic import AsyncAnthropic, AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle
from openai import AsyncOpenAI

from base_harness.testing import WireSurface
from base_harness.testing.environment import TRIPWIRE_BASE_URL

CONNECT_TIMEOUT_SECONDS = 0.5
CLAUDE_SURFACES = (
    WireSurface.ANTHROPIC,
    WireSurface.BEDROCK_MANTLE,
    WireSurface.BEDROCK_RUNTIME,
)

type ClaudeClient = AsyncAnthropic | AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock


def client_without_base_url(surface: WireSurface) -> ClaudeClient:
    if surface == WireSurface.ANTHROPIC:
        return AsyncAnthropic(max_retries=0, timeout=CONNECT_TIMEOUT_SECONDS)

    if surface == WireSurface.BEDROCK_MANTLE:
        return AsyncAnthropicBedrockMantle(max_retries=0, timeout=CONNECT_TIMEOUT_SECONDS)

    return AsyncAnthropicBedrock(max_retries=0, timeout=CONNECT_TIMEOUT_SECONDS)


@pytest.mark.parametrize("surface", CLAUDE_SURFACES)
async def test_a_client_without_base_url_hits_the_tripwire(surface: WireSurface) -> None:
    client = client_without_base_url(surface)

    try:
        assert str(client.base_url).rstrip("/") == TRIPWIRE_BASE_URL

        with pytest.raises(anthropic.APIConnectionError):
            await client.messages.create(
                model="claude-opus-5-5", max_tokens=8, messages=[{"role": "user", "content": "x"}]
            )
    finally:
        await client.close()


async def test_an_openai_client_without_base_url_hits_the_tripwire() -> None:
    async with AsyncOpenAI(max_retries=0, timeout=CONNECT_TIMEOUT_SECONDS) as client:
        assert str(client.base_url).rstrip("/") == TRIPWIRE_BASE_URL

        with pytest.raises(openai.APIConnectionError):
            await client.responses.create(model="gpt-6.2-sol", input="x")
