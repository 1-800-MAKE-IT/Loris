"""The values that cross the model client's boundary: one request in, one response out.

Contract
--------
Public names (frozen, slotted dataclasses):
- ``ModelRequest``: everything one model call needs.
  - ``scope: EventScope``: the thread, run and agent path every event of the call carries;
  - ``settings: ModelSettings``: the model and its limits;
  - ``system_prompt: str``: the rendered system prompt;
  - ``messages: tuple[ConversationMessage, ...]``: the conversation so far (graph state;
    the client never changes it);
  - ``tools: tuple[ToolDescription, ...]``: what the model is told about
    each tool, already in final order;
  - ``budget: RunBudgetLedger``: the run's ledger, which the call reserves and records in;
  - ``output_schema: Mapping[str, object] | None`` (default ``None``): ``None`` asks for a
    free-form reply; a JSON schema asks for structured output (the gate);
  - ``on_text: Callable[[str], None] | None`` (default ``None``): called with each piece of
    the reply's text as it arrives, to show it early. The reply holds the whole text either way.
    It must not raise: an error of its own would look like one of the reply.
- ``ModelResponse``: one completed call.
  - ``message: AssistantMessage``: the model's reply;
  - ``usage: TokenUsage``: the call's token usage.

Inputs and outputs: agents build a ``ModelRequest``; ``ModelClient.call`` returns a
``ModelResponse``.

Invariants: both are plain values with no behaviour; the ledger is the only mutable
object a request holds.

This module does NOT validate requests, translate messages or call models.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from base_harness.models.model_settings import ModelSettings
from base_harness.observability import EventScope
from base_harness.runtime import RunBudgetLedger
from base_harness.types import AssistantMessage, ConversationMessage, TokenUsage, ToolDescription

# ---- Request ----


@dataclass(frozen=True, slots=True)
class ModelRequest:
    """Everything one model call needs: scope, settings, prompt, history, tools and budget."""

    scope: EventScope
    settings: ModelSettings
    system_prompt: str
    messages: tuple[ConversationMessage, ...]
    tools: tuple[ToolDescription, ...]  # already in final order
    budget: RunBudgetLedger
    output_schema: Mapping[str, object] | None = None  # None: free-form reply; set: the gate
    on_text: Callable[[str], None] | None = None


# ---- Response ----


@dataclass(frozen=True, slots=True)
class ModelResponse:
    """One completed model call: the assistant message and its usage."""

    message: AssistantMessage
    usage: TokenUsage
