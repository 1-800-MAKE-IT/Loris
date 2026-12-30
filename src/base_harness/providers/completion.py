"""The values that cross a provider's boundary: one neutral request in, one neutral reply out.

Contract
--------
Public names (frozen, slotted dataclasses):
- ``CompletionRequest``: everything a provider needs to call a model once.
  - ``model: ModelEntry``: an entry of the provider's own table;
  - ``max_tokens: int``: the output token cap;
  - ``effort: EffortLevel | None``: a level the entry accepts; ``None``: the model's default;
  - ``system_prompt: str``;
  - ``messages: tuple[ConversationMessage, ...]``: the conversation so far, ending in a user
    message;
  - ``tools: tuple[ToolDescription, ...]``: already in their final order;
  - ``output_schema: Mapping[str, object] | None``: ``None`` asks for a free-form reply; a
    JSON schema asks for structured output;
  - ``on_text: Callable[[str], None] | None`` (default ``None``): called with each piece of
    the reply's text as it arrives, to show it early. The reply holds the whole text either way.
    It must not raise: an error of its own would look like one of the reply.
- ``CompletionReply``: what came back.
  - ``message: AssistantMessage``: our blocks, beside the provider's exact reply;
  - ``usage: TokenUsage``;
  - ``stop_reason: StopReason | None``: ``None`` when the stream ended before the reply was
    complete;
  - ``request_identifier: str | None``: the vendor's id of the request, for its support team.

Invariants: plain values with no behaviour and no vendor type.

This module does NOT validate or translate them; ``models.ModelClient`` builds the request
and each provider translates it.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from base_harness.providers.model_table import ModelEntry
from base_harness.types import (
    AssistantMessage,
    ConversationMessage,
    EffortLevel,
    StopReason,
    TokenUsage,
    ToolDescription,
)


@dataclass(frozen=True, slots=True)
class CompletionRequest:
    """One model call, in the library's own terms."""

    model: ModelEntry
    max_tokens: int
    effort: EffortLevel | None
    system_prompt: str
    messages: tuple[ConversationMessage, ...]
    tools: tuple[ToolDescription, ...]
    output_schema: Mapping[str, object] | None
    on_text: Callable[[str], None] | None = None


@dataclass(frozen=True, slots=True)
class CompletionReply:
    """The model's reply, in the library's own terms."""

    message: AssistantMessage
    usage: TokenUsage
    stop_reason: StopReason | None
    request_identifier: str | None
