# Contract: `models/`, the one model call wrapper

Each module's docstring states its rules in full; this page is the public API and the behaviour
other packages rely on.

Layer 3: it imports `errors`, `types`, `config`, `runtime`, `observability`, `providers` and
`pydantic`. It knows no vendor: it never imports an SDK, and translation belongs to the providers.

### `model_settings.py`
```python
class ModelSettings(HarnessSettings):
    model_identifier: ModelIdentifierField   # required; an entry of the provider's table
    max_tokens: int = 16000                  # at least 1
    effort: EffortLevel | None = None        # None: the model's own default
```
These are an agent's choices. Facts about a model (its price, wire name and accepted effort levels)
belong to the provider's table, and the cache lifetime to the provider's settings.

### `model_request.py`
```python
@dataclass(frozen=True, slots=True)
class ModelRequest:
    scope: EventScope
    settings: ModelSettings
    system_prompt: str
    messages: tuple[ConversationMessage, ...]
    tools: tuple[ToolDescription, ...]    # already in final order
    budget: RunBudgetLedger
    output_schema: Mapping[str, object] | None = None   # None: free-form reply; set: the gate
    on_text: Callable[[str], None] | None = None        # gets each piece of text as it arrives

@dataclass(frozen=True, slots=True)
class ModelResponse:
    message: AssistantMessage
    usage: TokenUsage
```

### `model_client.py`
```python
class ModelClient:
    def __init__(self, provider: ModelProvider, events: EventDispatcher) -> None
    def require_supported(self, settings: ModelSettings) -> ModelEntry
    async def call(self, request: ModelRequest) -> ModelResponse
```
`require_supported` returns the provider's entry for the model, or raises `ConfigurationError` when
it is not listed or does not accept the effort level. `AgentLoop` calls it when an agent is built, so
a wrong model id stops an application before its first call.

`call` does these steps in order:
1. `require_supported`, then `budget.reserve_model_call(model, is_priced=entry.price is not None)`.
   Either may raise; nothing is sent and no event is emitted then.
2. It emits `ModelCallStarted`.
3. `reply = await provider.complete(CompletionRequest(...))`. A `ModelError` emits `ModelCallFailed`
   and propagates; any other exception propagates without an event.
4. `cost = entry.price.cost_of(reply.usage)`, or `None` when the model is unpriced.
5. It emits `ModelCallCompleted`, then `budget.record_usage(usage, cost)`.
6. A reply that cannot be used raises, after its cost is recorded:

| `stop_reason` | Error |
|---|---|
| `None` | `ModelResponseInvalidError("The reply stream ended before the reply was complete.")` |
| `TRUNCATED` | `ModelOutputTruncatedError(f"The reply hit max_tokens ({settings.max_tokens}) before it finished.")` |
| `REFUSED` | `ModelRefusalError("The model declined the request.")` |
| `CONTEXT_WINDOW_EXCEEDED` | `ModelContextWindowExceededError("The conversation exceeds the model's context window.")` |

7. It returns `ModelResponse(reply.message, reply.usage)`.

Events use `time.time()`; latency is `time.perf_counter()` around step 3. A cancelled call, or one
that dies on a bug, leaves `ModelCallStarted` without a partner: the `AgentRunFinished` of the agent
around it carries the error code.

### `__init__.py`
Re-exports exactly: `ModelSettings`, `ModelRequest`, `ModelResponse` and `ModelClient`.

### Tests
- `tests/integration/models/test_models_client.py`: usage, cost, the ledger and both events; a tool
  call; two rate limits then success, and three that fail; an unpriced call has no cost.
- `tests/integration/models/test_models_client_failures.py`: a refusal, a full context window and a
  cut-off reply raise after the events and the budget record; a key with a trailing newline never
  appears in the traceback; a reached cap, an unpriced model under a cost cap, an unlisted model and
  an unaccepted effort level send nothing; an exception that is not a model error propagates raw.
- `tests/integration/models/test_models_recorded_requests.py`: a whole run sends exactly the recorded
  requests to each Claude endpoint.
