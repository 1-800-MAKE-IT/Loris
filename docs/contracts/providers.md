# Contract: `providers/`, where models are served

Each module's docstring states its rules in full; this page is the public API and the behaviour
other packages rely on.

- Layer 2. It imports `errors`, `types`, `config`, `pydantic`, `anthropic`, `openai`, `botocore` and
  the standard library.
- It is the only library package that imports a vendor's SDK, and no SDK type or exception leaves it.
- A provider translates the library's own messages, tools and settings to one wire format, and the
  reply back. Two formats cover every provider: Anthropic Messages and OpenAI Responses.

### `completion.py`
```python
@dataclass(frozen=True, slots=True)
class CompletionRequest:
    model: ModelEntry                       # an entry of the provider's own table
    max_tokens: int
    effort: EffortLevel | None              # one the entry accepts; None: the model's default
    system_prompt: str
    messages: tuple[ConversationMessage, ...]
    tools: tuple[ToolDescription, ...]      # already in final order
    output_schema: Mapping[str, object] | None   # None: free-form reply; set: structured output

@dataclass(frozen=True, slots=True)
class CompletionReply:
    message: AssistantMessage
    usage: TokenUsage
    stop_reason: StopReason | None          # None: the stream ended before the reply was complete
    request_identifier: str | None          # the vendor's id of the request, for support
```

### `model_provider.py`
```python
class ModelProvider(Protocol):
    @property
    def provider_name(self) -> str: ...
    @property
    def models(self) -> ModelTable: ...
    async def complete(self, request: CompletionRequest) -> CompletionReply: ...
    async def __aenter__(self) -> Self: ...        # returns self; does nothing else
    async def __aexit__(self, *exception_details: object) -> None: ...   # closes the SDK client
```
What every implementation keeps:
- One `complete` is one request, always streamed. The SDK does the retries.
- A failure raises a `ModelError` of the catalogue `from` the SDK's error. Anything else propagates
  raw: it is a bug, or a cancellation.
- An error never carries the HTTP library's error beneath the SDK's: it can quote an API key.
- `messages` and `tools` are never changed.
- An assistant message whose `native_reply` came from a provider of the same name is sent back
  exactly as it was received. Any other is rebuilt from its blocks, without the reasoning.

### `model_table.py`
- `ModelPrice`: `input_per_million`, `output_per_million`, `cache_read_per_million` and
  `cache_write_per_million`, all required; `cost_of(usage) -> float` is the one cost formula. One
  price whatever the prompt length: Claude Haiku 5.5 costs five times more for a prompt over 100,000
  tokens, so its cost is underestimated there.
- `ModelEntry`: what the library must know about one model at one provider.

| Field | Meaning |
|---|---|
| `model_identifier` | The neutral id that agent settings use |
| `wire_name` | The provider's own name for the model |
| `reasoning` | Whether requests ask the model to reason: `thinking: adaptive`, or OpenAI's encrypted reasoning |
| `effort_levels` | The effort levels it accepts; may be empty |
| `price` | `ModelPrice`, or `None` (the default) for an unpriced model |

- `ModelTable(entries)`: `entry_for(model, effort) -> ModelEntry` raises `ConfigurationError` for a
  model that is not listed or an effort level it does not accept.

### `connection_settings.py`
`TimeoutSettings` (`request_timeout_seconds = 600.0`, `connect_timeout_seconds = 10.0`), the
`EndpointAddress` field type (an http or https URL with a host, no query or fragment) and
`read_api_key(variable, *, provider_name) -> str`. The last returns the key in that environment
variable and raises `ModelAuthenticationError` naming the variable when it is unset or empty. With
`None` it returns a placeholder, for a local server that needs no key.

### `provider_settings.py`
All are `HarnessSettings`. A field without a default is required.

| Settings | Fields |
|---|---|
| `AnthropicMessagesProviderSettings` | `kind: "anthropic_messages"`, `name`, `api_key_environment_variable: str \| None`, `models`, `base_url = None`, `cache_lifetime = "5m"`, `timeouts`, `max_retries = 2` |
| `OpenAIResponsesProviderSettings` | `kind: "openai_responses"`, `name`, `api_key_environment_variable: str \| None`, `models`, `base_url = None`, `timeouts`, `max_retries = 2` |
| `BedrockProviderSettings` | `kind: "bedrock"`, `aws_region`, `endpoint: "mantle" \| "runtime"`, `models`, `aws_profile = None`, `base_url = None`, `cache_lifetime = "5m"`, `timeouts`, `max_retries = 2` |

- `ProviderSettings` is their union, chosen by `kind`; `ProviderSettingsDocument{provider}` is the
  shape of a provider YAML file.
- `models` holds at least one entry and names each model once.
- `name` appears in events and errors, and marks which provider a stored reply came from.
- `api_key_environment_variable` names a variable, never a key. It is always written; `null` means the
  server needs none. A provider reads no other key variable, so one company's key is never sent to
  another.
- `cache_lifetime` is `"5m"`, `"1h"` or `null`, which sends no cache markers.
- A `base_url` of `None` is the official endpoint of the format, as its SDK resolves it.

### Providers
- `AnthropicMessagesProvider(settings)`: Claude and local servers. (DeepSeek serves this format too, but
  ignores the output schema in it.)
- `BedrockProvider(settings)`: Claude on AWS, `provider_name` `"bedrock_mantle"` or
  `"bedrock_runtime"`. Credentials come from the AWS chain. `bedrock_errors.py` turns botocore errors
  into `ModelAuthenticationError` without quoting their text.
- `OpenAIResponsesProvider(settings)`: OpenAI and DeepSeek. Nothing is stored on their side
  (`store: false`).
- `build_model_provider(settings) -> ModelProvider` matches on `kind`.

### The Anthropic Messages format
`anthropic_requests.py` builds the request, `anthropic_replies.py` reads the reply, and
`anthropic_call.py` makes the call for both providers that speak it.
- At most two cache markers: the system block, and the last block of the last message.
- `tool_choice` is always `auto`.
- Tool arguments and results become `tool_use` and `tool_result` blocks.

### The OpenAI Responses format
`openai_requests.py` builds the request and `openai_replies.py` reads the reply.
- The system prompt is `instructions`. A failed tool result starts with `Error: `, because the format
  has no error flag.
- Reasoning comes back encrypted (OpenAI) or as plain text (DeepSeek) and is sent back unchanged with the rest of the reply.
- A refusal part or a content filter is `REFUSED`; `max_output_tokens` is `TRUNCATED`.

### Errors
`sdk_errors.py` maps by HTTP status, for both SDKs:

| Status | Error |
|---|---|
| 401, 403 | `ModelAuthenticationError` |
| 404 | `ModelNotFoundError` |
| 429 | `ModelRateLimitError` |
| 500 and above, or an error inside a stream that began with 200 | `ModelOverloadedError` |
| 400, 413, 422, 431 | `ModelRequestInvalidError` |
| 408, or no connection | `ModelConnectionError` |
| any other | `ModelError` |

A reply without any message is a `ModelResponseInvalidError`. The message is
`<provider name>: <the SDK's text>` and the details hold `provider_name`.

### `__init__.py`
Re-exports exactly: `ModelProvider`, `CompletionRequest`, `CompletionReply`, `ModelEntry`,
`ModelPrice`, `ModelTable`, `TimeoutSettings`, the three settings classes, `ProviderSettings`,
`ProviderSettingsDocument`, the three providers and `build_model_provider`.

Example provider files are in `graphs/configs/providers/`.

### Tests
- `test_providers_settings.py`: the discriminator, the `base_url` rule and the unique models.
- `test_providers_model_table.py`: the cost formula; an unlisted model and an unaccepted effort level.
- `test_providers_connection.py`: a missing key names its variable; no other variable is read.
- `test_providers_anthropic_requests.py` and `test_providers_openai_requests.py`: what is placed where,
  a reply of the same provider sent back unchanged, and one of another provider rebuilt.
- `test_providers_sdk_errors.py`: one case per row of the table, for both SDKs.
- `test_providers_bedrock_provider.py`: the client class, region and profile per endpoint; credential
  errors translate without their text, and nothing else does.
- `tests/integration/providers/`: one round trip per provider against the fake server, and how the
  Responses format's replies and in-stream failures are read.
