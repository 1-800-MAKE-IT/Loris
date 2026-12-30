"""``ModelProvider``: the injection point that says where models are served and how to call them.

Contract
--------
``class ModelProvider(Protocol)``:
- ``provider_name: str`` (read-only): for events and errors, and the mark on every stored reply.
- ``models: ModelTable`` (read-only): the models of the provider's settings.
- ``async complete(request: CompletionRequest) -> CompletionReply``: one model call.
- ``async __aenter__() -> Self``: returns the provider; does nothing else.
- ``async __aexit__(*exception_details) -> None``: closes the SDK client.

What every implementation keeps:
- The SDK client is built in the constructor, with the settings' timeouts and
  ``max_retries``. The SDK does the retries, and the reply is always streamed.
- A failed call raises a ``ModelError`` of the catalogue ``from`` the SDK's error. Any other
  exception propagates raw: a bug, or a cancellation.
- An error never carries the HTTP library's error beneath the SDK's: it can quote an API key.
- No SDK type leaves the provider, and the request is never changed.
- An assistant message whose ``native_reply`` names this provider is sent back exactly as it
  was received. Any other is rebuilt from its blocks, without the reasoning.

This module defines no implementation: see ``anthropic_messages_provider.py``,
``bedrock_provider.py`` and ``openai_responses_provider.py``.
"""

from typing import Protocol, Self

from base_harness.providers.completion import CompletionReply, CompletionRequest
from base_harness.providers.model_table import ModelTable


class ModelProvider(Protocol):
    """Serves models: a name, a table of models and one way to call them."""

    @property
    def provider_name(self) -> str:
        """The name in events, errors and stored replies."""
        ...

    @property
    def models(self) -> ModelTable:
        """The models this provider serves."""
        ...

    async def complete(self, request: CompletionRequest) -> CompletionReply:
        """Make one model call."""
        ...

    # ---- Context manager ----

    async def __aenter__(self) -> Self:
        """Return the provider; do nothing else."""
        ...

    async def __aexit__(self, *exception_details: object) -> None:
        """Close the SDK client."""
        ...
