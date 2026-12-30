# Contract: `testing/`, the fake model server and the safety net

**Purpose:** run the **real** SDK clients end to end, offline, against a local HTTP
server:
- it scripts the model's replies;
- it records what crossed the wire;
- it rejects the protocol mistakes our agent loop could make.

It is test tooling: the library never imports it.

Imports: the standard library only.
It never imports `base_harness` packages other than `testing` itself.

## Surfaces

### `wire_surfaces.py`
```python
class WireSurface(StrEnum):
    ANTHROPIC = "anthropic"
    BEDROCK_MANTLE = "bedrock_mantle"
    BEDROCK_RUNTIME = "bedrock_runtime"
    OPENAI_RESPONSES = "openai_responses"

@dataclass(frozen=True, slots=True)
class RoutedRequest:
    surface: WireSurface
    path_model_identifier: str | None   # bedrock-runtime only (URL-decoded from the path)
    runtime_streaming: bool             # True for invoke-with-response-stream

def route_request(path: str) -> RoutedRequest | None   # POST paths only
def base_url_for(surface: WireSurface, port: int) -> str
```
| Path | Surface | `base_url_for` |
|---|---|---|
| `/v1/messages` | ANTHROPIC | `http://127.0.0.1:<port>` |
| `/anthropic/v1/messages` | BEDROCK_MANTLE | `http://127.0.0.1:<port>/anthropic` |
| `/v1/responses` | OPENAI_RESPONSES | `http://127.0.0.1:<port>/v1` |
| `/model/{id}/invoke` | BEDROCK_RUNTIME, `runtime_streaming=False` | `http://127.0.0.1:<port>` |
| `/model/{id}/invoke-with-response-stream` | BEDROCK_RUNTIME, `runtime_streaming=True` | (same) |

Any other path gives `None`.

## Requests and journal

### `recorded_request.py`
`@dataclass(frozen=True, slots=True) class RecordedRequest`, with fields:
- `surface: WireSurface`;
- `path: str`;
- `headers: Mapping[str, str]`, with lower-cased names;
- `body: Mapping[str, object]`, the parsed JSON;
- `streaming: bool`. This is `runtime_streaming` on RUNTIME, and
  `body.get("stream") is True` elsewhere.

Read-only properties:
- `model_identifier`: `body.get("model")`, or the path model id on RUNTIME;
- `messages: tuple[Mapping, ...]`; on OPENAI_RESPONSES, the `input` items;
- `system_text: str`, the joined text of a string or block-list `system`; on OPENAI_RESPONSES,
  `instructions`;
- `tool_names: tuple[str, ...]`, the declared tools;
- `last_user_text: str`, the text blocks of the last user message;
- `last_tool_results: tuple[Mapping, ...]`, the tool_result blocks of the last user
  message; on OPENAI_RESPONSES, the `function_call_output` items at the end of the input.

### `request_journal.py`
`RequestJournal`, thread-safe with one lock:
- `record_request(request)`, `record_failure(description: str)`;
- `requests -> tuple[RecordedRequest, ...]`, `failures -> tuple[str, ...]`;
- `assert_no_failures()` raises `AssertionError` listing the failures.

## Scripted replies

### `simulated_responses.py`
```python
@dataclass(frozen=True, slots=True)
class SimulatedResponse:
    content: tuple[Mapping[str, object], ...]
    stop_reason: str | None   # None: the reply was cut off before its stop reason
    usage: Mapping[str, object]

def text_reply(text: str, *, usage: Mapping[str, object] | None = None) -> SimulatedResponse
def tool_use_reply(tool_name: str, arguments: Mapping[str, object], *, text: str | None = None, usage=None) -> SimulatedResponse
def multi_tool_use_reply(calls: Sequence[tuple[str, Mapping[str, object]]], *, usage=None) -> SimulatedResponse
def emit_output_reply(arguments: Mapping[str, object], *, usage=None) -> SimulatedResponse   # tool_use_reply("emit_output", ...)
def refusal_reply(*, usage=None) -> SimulatedResponse          # empty content, stop_reason "refusal"
def max_tokens_reply(text: str, *, usage=None) -> SimulatedResponse   # stop_reason "max_tokens"
def complete_message(response: SimulatedResponse, *, model: str) -> dict[str, object]
```
- A `tool_use` id is `"toolu_" + uuid4().hex`, fixed when the reply is built. So each
  reply object is sent once: a script never reuses one reply object (`[reply] * 2`
  would repeat an id, which rule 4 of `message_validation` rejects).
- The default usage is `{"input_tokens": 10, "output_tokens": 5, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}`.
- `stop_reason` is `"tool_use"` when a `tool_use` block exists, otherwise `"end_turn"`,
  except for the explicit replies above.
- `complete_message` returns:
  ```python
  {"id": "msg_" + uuid4().hex, "type": "message", "role": "assistant", "model": model,
   "content": [...], "stop_reason": ..., "stop_sequence": None, "usage": {...}}
  ```

### `simulated_errors.py`
- `@dataclass(frozen=True, slots=True) class SimulatedError{status: int, error_type: str, message: str, headers: Mapping[str, str]}`.
- Builders:

  | Builder | `status`, `error_type` |
  |---|---|
  | `rate_limited()` | 429, `rate_limit_error`, with header `retry-after-ms: 1` (the SDK honours it, so a retry is fast; it ignores `retry-after: 0`) |
  | `overloaded()` | 529, `overloaded_error` |
  | `authentication_failed()` | 401, `authentication_error` |
  | `invalid_request(message)` | 400, `invalid_request_error` |
  | `not_found()` | 404, `not_found_error` |

- `error_body(error) -> dict` returns
  `{"type": "error", "error": {"type": ..., "message": ...}}`. Both SDKs read it.

### `simulated_policies.py`
- `type SimulatedReply = SimulatedResponse | SimulatedError`.
- `class SimulatedModelPolicy(Protocol): def respond(self, request: RecordedRequest) -> SimulatedReply`.
- `ScriptedPolicy(replies: Sequence[SimulatedReply])` gives one reply per request, in
  order. When the script is exhausted it raises `AssertionError("script exhausted")`.
- `RoutedPolicy(routes: Mapping[str, SimulatedModelPolicy])` delegates to the first route
  whose key is a substring of `request.system_text`. No match raises `AssertionError`.

## Protocol rules (only the ones that catch our bugs)

### `message_validation.py`
`message_violations(body: Mapping[str, object]) -> tuple[str, ...]` returns one sentence
per broken rule:
1. `messages` is a non-empty list, and the first and the last message have role `user`.
2. Every message has non-empty content, and no text block has empty text.
3. Every `tool_use` id is answered by exactly one `tool_result`
   in the next message. Those `tool_result` blocks come first in that message, and every
   `tool_result` answers a `tool_use` of the message immediately before it.
4. `tool_use` ids are unique across the conversation.

Consecutive messages of one role are valid: the API combines them into a single turn (API
reference, `messages`).

Each validator reports the first offence per rule. The empty-text rule also covers text
blocks nested in a `tool_result`.

### `request_validation.py`
`request_violations(body, *, surface) -> tuple[str, ...]`:
1. `model` is a non-empty string, and `max_tokens` is a positive int.
2. Every declared tool name matches `^[a-zA-Z0-9_-]{1,64}$`. The history may call a tool that is
   not declared: the model invented the name, and the agent answered with an error.
3. `tool_choice`, if present, has `type` `"auto"` or `"none"` (forced choice is
   rejected).
4. There are at most 4 `cache_control` markers in total: top-level, system blocks, tools
   and top-level message content blocks.
5. `thinking`, if present, equals `{"type": "adaptive"}`. `temperature`, `top_p` and
   `top_k` are absent.
6. On `BEDROCK_RUNTIME` there is no top-level `cache_control`: the real endpoint has no
   automatic caching and answers that field with a 400.

### `responses_validation.py`
`responses_violations(body) -> tuple[str, ...]`, for the OpenAI Responses format:
1. `model` is a non-empty string, and `max_output_tokens` an int of at least 16.
2. `store` is `False`.
3. Every tool is a function with a well-formed name, and `tool_choice` is never forced.
4. `input` is a non-empty list.
5. Every `function_call` is answered by exactly one later `function_call_output`, every output
   answers an earlier call, and no two calls share a `call_id`.
6. Every `reasoning` item holds its `encrypted_content` or its plain `content`, and is followed by
   another item of the same reply.

## Encoding

### `stream_encoding.py`
- `stream_events(message: Mapping) -> tuple[dict, ...]` gives the Messages stream events
  in order: `message_start` (empty content, input usage), then per block a
  `content_block_start`, one delta and a `content_block_stop`, then `message_delta`
  (stop reason, output usage) and `message_stop`. The delta is:
  - `text_delta` for text;
  - `input_json_delta` with `json.dumps(input)` for tool_use;
  - `thinking_delta` then `signature_delta` for thinking.
- `message_start` carries `stop_reason: None` and `output_tokens: 0`, the shape the SDK
  expects. Any other block type raises `InvalidSimulationError`.
- `compact_json(value) -> str` writes JSON as the API does: compact, with raw characters.
- `framed_events(events) -> bytes` gives each event as
  `"event: <type>\ndata: <compact json>\n\n"`; `server_sent_events(message)` frames a message's events.

### `aws_event_stream.py`
`encode_message_as_event_stream_frames(message) -> tuple[bytes, ...]` gives one binary frame per
stream event, as `InvokeModelWithResponseStream` sends them. `encode_event_stream_frame(headers,
payload) -> bytes` writes one frame; the module docstring holds the byte layout.

### `responses_encoding.py`
- `complete_response(response, *, model) -> dict` writes a `SimulatedResponse` as a Responses API
  object: text as a message item, `tool_use` as a `function_call` and thinking as `reasoning`. The stop
  reason sets the status, and `usage` counts cached tokens inside `input_tokens`, as OpenAI does.
- `response_events(response) -> bytes` streams it: `response.created`, one
  `response.output_text.delta` per text and one `response.output_item.done` per item, then the final event with the whole response. A reply that was
  cut off has no final event.

## Server

### `request_handler.py`
```python
class FakeModelHttpServer(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, policy: SimulatedModelPolicy, journal: RequestJournal) -> None
        # super().__init__(("127.0.0.1", 0), FakeModelRequestHandler), then stores both
        # as the public attributes policy and journal.
```
`class FakeModelRequestHandler(BaseHTTPRequestHandler)` with
`protocol_version = "HTTP/1.1"`.
- It reads `policy` and `journal` through `cast(FakeModelHttpServer, self.server)`.
- `log_message` is silenced.

`do_POST` does these steps in order:
1. It reads exactly `Content-Length` bytes first, so the connection stays usable
   whatever happens next.
2. `route_request(self.path)`. `None` gives 404 and a journal failure.
3. Invalid JSON, or a body that is not an object, gives 400 `invalid_request_error` and
   a journal failure.
4. It builds the `RecordedRequest` and calls `journal.record_request`.
5. `wire_answers.build_answer` checks the request, asks the policy and encodes its reply. Any
   exception it raises gives 500 with the header `x-should-retry: false` (the SDK never retries a
   test bug), and a journal failure with the exception text.
6. It writes the answer. Every response sets `Content-Length` and writes the full body
   at once.

### `wire_answers.py`
`build_answer(request, policy, journal) -> HttpAnswer` (status, content type, body, headers):
1. It applies the rules of the request's format. On BEDROCK_RUNTIME the body carries no `model`, so
   the path id fills it in. A violation gives 400 `invalid_request_error`, its sentences joined by
   `"; "`, and a journal failure. The policy is not asked.
2. It calls `policy.respond(request)`. A `SimulatedError` is answered with its status, its headers and
   `error_body`.
3. It writes a `SimulatedResponse` in the request's format: as JSON, or when streaming as
   `text/event-stream` (`application/vnd.amazon.eventstream` on RUNTIME).

### `fake_model_server.py`
```python
class FakeModelServer:
    def __init__(self, policy: SimulatedModelPolicy) -> None
    def __enter__(self) -> Self   # ThreadingHTTPServer(("127.0.0.1", 0), FakeModelRequestHandler) on a daemon thread
    def __exit__(self, *exception_details: object) -> None   # shutdown() then server_close()
    @property
    def journal(self) -> RequestJournal
    @property
    def port(self) -> int
    def base_url_for(self, surface: WireSurface) -> str
```
- `__init__` creates the `RequestJournal` and stores the policy.
- `__enter__` builds `FakeModelHttpServer(policy, journal)`, then
  starts `serve_forever(poll_interval=0.05)` on a daemon `threading.Thread`, so each
  exit takes about 50 ms.
- `__exit__` calls `shutdown()`, then `server_close()`, then joins the thread.
- `port` is `server_address[1]`, and `base_url_for` delegates to
  `wire_surfaces.base_url_for`.
- Handler threads are daemon threads. One may still serve an open keep-alive connection
  briefly after `__exit__`; joining them could deadlock, so it is documented, not handled.
- No other checks: for example, reading `port` before `__enter__` fails with the raw
  `AttributeError`.

### `testing_errors.py`
`InvalidSimulationError`, an `AssertionError`. The policies raise plain `AssertionError`.

## The safety net

### `environment.py`
`applied_fake_credentials()` is a context manager. While it is applied, no Anthropic, Amazon
Bedrock or OpenAI client can reach a real provider or use a real credential:
- the credentials are fake, and a client built without a `base_url` aims at `127.0.0.1:9`, where
  nothing listens;
- every variable, profile and file from which the clients of the four surfaces read a real
  credential is hidden, and so is every other variable whose name ends in `_API_KEY`;
- no proxy sees a request, and LangSmith tracing is off.

The previous environment is restored exactly at the end.

### The root `conftest.py`
It applies the safety net to every offline test session, for the library and the coding harness.
Its docstring is the contract. Never weaken it.

### `__init__.py`
Re-export: `FakeModelServer`, `WireSurface`, `RecordedRequest`, `RequestJournal`,
`SimulatedModelPolicy`, `SimulatedReply`, `ScriptedPolicy`, `RoutedPolicy`,
`SimulatedResponse`, `SimulatedError`, `text_reply`, `tool_use_reply`,
`multi_tool_use_reply`, `emit_output_reply`, `refusal_reply`, `max_tokens_reply`,
`rate_limited`, `overloaded`, `authentication_failed`, `invalid_request`, `not_found`
and `applied_fake_credentials`.

## Tests

| File | What it proves |
|---|---|
| `unit/testing/test_fake_model_environment.py` | The fake values are applied, every credential source in a written-out list is hidden, the environment is restored (also after an error), and an SDK or botocore really reads each credential and endpoint name. |
| `unit/testing/test_fake_model_message_validation.py` | Valid histories pass, and each way to break a rule gives one sentence. |
| `unit/testing/test_fake_model_request_validation.py` | The same for requests; only bedrock-runtime refuses automatic caching. |
| `unit/testing/test_fake_model_responses_validation.py` | One broken request per rule of the Responses format. |
| `unit/testing/test_fake_model_policies.py` | Script order and exhaustion; the first matching route answers, and no match raises. |
| `unit/testing/test_fake_model_stream_encoding.py` | The event order for thinking, text and tool_use blocks; an unknown block type raises. |
| `unit/testing/test_fake_model_aws_event_stream.py` | botocore and the SDK decode the frames. |
| `integration/testing/test_fake_model_surfaces.py` | On each surface the real SDK rebuilds the scripted reply, created or streamed. |
| `integration/testing/test_fake_model_errors.py` | Each simulated error raises the matching SDK exception; a protocol violation is refused and recorded, and the policy is never asked. |
| `integration/testing/test_fake_model_credential_tripwire.py` | A client built without a `base_url` hits the tripwire. |
| `integration/testing/test_fake_model_safety_net_processes.py` | The safety net holds in a fresh process, and a live session runs no offline test. |

`tests/integration/testing/conftest.py` holds the `client_for` fixture, which builds the real SDK
client for each surface.
