"""``ModelClient``: the one place where the library calls a model, whoever serves it.

Contract
--------
``class ModelClient(provider: ModelProvider, events: EventDispatcher)``:
- ``require_supported(settings: ModelSettings) -> ModelEntry``: the provider's entry for the
  model. ``ConfigurationError`` when it is not listed or does not accept the effort level.
- ``async call(request: ModelRequest) -> ModelResponse`` does these steps in order:
  1. ``require_supported``, then reserves the call in the budget. Either may raise; nothing
     has been sent and no event emitted then;
  2. emits ``ModelCallStarted``;
  3. ``provider.complete``. A ``ModelError`` emits ``ModelCallFailed`` and propagates; any
     other exception propagates without an event;
  4. the cost, ``None`` when the model is unpriced;
  5. emits ``ModelCallCompleted``, then ``request.budget.record_usage(usage, cost)``;
  6. raises for a reply that cannot be used: ``ModelResponseInvalidError`` when it was cut off
     before its stop reason, else ``ModelOutputTruncatedError``, ``ModelRefusalError`` or
     ``ModelContextWindowExceededError``;
  7. returns ``ModelResponse(message, usage)``.

Clocks: events use ``time.time()``; latency is ``time.perf_counter()`` around step 3.
Invariants: events and the ledger see the neutral model id. The request is never changed.

This module knows no vendor. It does NOT translate messages or errors (the providers do),
retry (the SDKs do) or decide what an agent does with a response.
"""

import time

from base_harness.errors import (
    ModelContextWindowExceededError,
    ModelError,
    ModelOutputTruncatedError,
    ModelRefusalError,
    ModelResponseInvalidError,
)
from base_harness.models.model_request import ModelRequest, ModelResponse
from base_harness.models.model_settings import ModelSettings
from base_harness.observability import (
    EventDispatcher,
    ModelCallCompleted,
    ModelCallFailed,
    ModelCallStarted,
)
from base_harness.providers import CompletionRequest, ModelEntry, ModelProvider
from base_harness.types import ModelIdentifier, StopReason, text_of_message

# ---- Client ----


class ModelClient:
    """Calls models through the injected provider: budget, events, usage and cost."""

    def __init__(self, provider: ModelProvider, events: EventDispatcher) -> None:
        self._provider = provider
        self._events = events

    def require_supported(self, settings: ModelSettings) -> ModelEntry:
        """Return the provider's entry for the model, once it accepts these settings."""
        return self._provider.models.entry_for(settings.model_identifier, settings.effort)

    async def call(self, request: ModelRequest) -> ModelResponse:
        """Make one model call for ``request``; see the module docstring for the steps."""
        settings = request.settings
        model_identifier = ModelIdentifier(settings.model_identifier)
        provider_name = self._provider.provider_name

        # ---- 1. The model, and the call's place in the run budget ----
        model = self.require_supported(settings)
        request.budget.reserve_model_call(model_identifier, is_priced=model.price is not None)

        # ---- 2. Started ----
        self._events.emit(
            ModelCallStarted(
                scope=request.scope,
                occurred_at=time.time(),
                model_identifier=model_identifier,
                provider_name=provider_name,
            )
        )

        # ---- 3. The call ----
        started_at = time.perf_counter()

        try:
            reply = await self._provider.complete(
                CompletionRequest(
                    model=model,
                    max_tokens=settings.max_tokens,
                    effort=settings.effort,
                    system_prompt=request.system_prompt,
                    messages=request.messages,
                    tools=request.tools,
                    output_schema=request.output_schema,
                    on_text=request.on_text,
                )
            )
        except ModelError as error:
            self._events.emit(
                ModelCallFailed(
                    scope=request.scope,
                    occurred_at=time.time(),
                    model_identifier=model_identifier,
                    provider_name=provider_name,
                    error_code=error.error_code,
                    latency_seconds=time.perf_counter() - started_at,
                )
            )
            raise

        latency_seconds = time.perf_counter() - started_at

        # ---- 4. Cost ----
        cost = None if model.price is None else model.price.cost_of(reply.usage)

        # ---- 5. Completed, and charged to the run ----
        self._events.emit(
            ModelCallCompleted(
                scope=request.scope,
                occurred_at=time.time(),
                model_identifier=model_identifier,
                provider_name=provider_name,
                usage=reply.usage,
                estimated_cost=cost,
                latency_seconds=latency_seconds,
                stop_reason=reply.stop_reason,
                text_preview=self._events.preview(text_of_message(reply.message)),
                request_identifier=reply.request_identifier,
            )
        )

        request.budget.record_usage(reply.usage, cost)

        # ---- 6. Replies that cannot be used ----
        match reply.stop_reason:
            case None:
                raise ModelResponseInvalidError(
                    "The reply stream ended before the reply was complete."
                )

            case StopReason.TRUNCATED:
                raise ModelOutputTruncatedError(
                    f"The reply hit max_tokens ({settings.max_tokens}) before it finished."
                )

            case StopReason.REFUSED:
                raise ModelRefusalError("The model declined the request.")

            case StopReason.CONTEXT_WINDOW_EXCEEDED:
                raise ModelContextWindowExceededError(
                    "The conversation exceeds the model's context window."
                )

        # ---- 7. Response ----
        return ModelResponse(reply.message, reply.usage)
