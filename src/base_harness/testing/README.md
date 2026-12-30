# Testing

**Job: run the whole system offline, with the real SDK, against a server that behaves like the provider.**
You script the model's replies; everything else is the code that runs in production.

It stands apart from the layers. It imports only the standard library, and no library, workflow or
eval code may import it. Your tests do.

## Why a server, not a mock

A mock replaces the SDK, so it cannot notice a request the API would reject. Here the official
client sends real HTTP to a local port, and the server checks each request against the API's rules
before it answers.

```
your agent → ModelClient → provider → real SDK ──HTTP──> FakeModelServer
                                                          ├─ checks the request
                                                          ├─ records it in the journal
                                                          └─ sends your scripted reply
```

## What is in here

| Files | What they do |
|---|---|
| `fake_model_server.py`, `request_handler.py`, `wire_answers.py` | The server, how it handles one request, and what it answers |
| `wire_surfaces.py` | The four endpoints it imitates: the Anthropic API, Bedrock Mantle, Bedrock Runtime and OpenAI Responses |
| `simulated_policies.py` | `ScriptedPolicy` (replies in order) and `RoutedPolicy` (one script per agent) |
| `simulated_responses.py`, `simulated_errors.py` | Build replies and errors: `text_reply`, `emit_output_reply`, `rate_limited` and others |
| `message_validation.py`, `request_validation.py`, `responses_validation.py` | The rules a request must follow: two files for the Messages format, one for Responses |
| `stream_encoding.py`, `aws_event_stream.py`, `responses_encoding.py` | Write replies in the streaming formats of Anthropic, AWS and OpenAI |
| `recorded_request.py`, `request_journal.py` | What was received, so a test can look at it |
| `environment.py` | `applied_fake_credentials`, the safety net |
| `testing_errors.py` | The error for a simulation that is itself wrong |

## Use it

[`src/base_harness/README.md`](../README.md) has a complete example. The steps:

1. Enter `applied_fake_credentials()`. This repository's `conftest.py` already does it for its tests.
2. Start `FakeModelServer(policy)` and point the provider's `base_url` at
   `server.base_url_for(WireSurface.ANTHROPIC)`, or the surface your provider speaks. DeepSeek uses
   `OPENAI_RESPONSES`, and a local server `ANTHROPIC`.
3. Run your agent or workflow as usual.
4. Call `server.journal.assert_no_failures()`. A request that breaks a rule gets a 400 and is written
   there.

With several agents use `RoutedPolicy`: it picks a script by a piece of the agent's system prompt,
such as `"You are analyst."`.

The same script works on every surface: the server writes each reply in that surface's format.
A reply object is sent once, because its tool call has a unique id. Build a new one for each call.

## The safety net

While `applied_fake_credentials()` is applied, every real key, token and profile is hidden, and a
client that was not given an address calls a local port where nothing listens. A mistake in a test
therefore fails; it cannot cost money. LangSmith tracing is off too. Never weaken it.

## What it cannot tell you

It checks the rules our code could break, not every rule of the API, and it does not think: how well
a prompt works needs a real model. That is the job of the [evals](https://github.com/1-800-MAKE-IT/base_harness/tree/main/evals).

Exact API: [`docs/contracts/testing.md`](../../../docs/contracts/testing.md).
