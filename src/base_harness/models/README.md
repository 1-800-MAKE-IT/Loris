# Models

**Job: make every call to Claude, in one place.** Agents, the gate and the eval judge all go through
`ClaudeModelClient.call`, so the budget check, prompt caching, cost, events and error handling
exist once and cannot be bypassed.

Layer 3. It uses the client of `providers`, the budget of `runtime` and the events of
`observability`.

## What is in here

| File | What it holds |
|---|---|
| `model_settings.py` | `ModelSettings`: model, output limit, effort, thinking, caching |
| `model_request.py` | `ModelRequest` and `ModelResponse`: what goes in and what comes out |
| `request_parameters.py` | Builds the exact API request; a pure function |
| `model_client.py` | `ClaudeModelClient`: the one call |
| `error_translation.py` | Turns SDK exceptions into the library's errors |

## What happens in one call

1. **Budget.** The run's ledger reserves the call. If a cap is reached, nothing is sent.
2. **Request.** The settings and the conversation become API parameters. The conversation is copied,
   so building a request never changes the agent's state.
3. **Send.** The reply is always streamed, so a long one does not time out. The SDK does the retries.
4. **Usage and cost.** The five token counts are read from the reply and priced.
5. **Events and ledger.** The call is reported and added to the run's totals, also when the reply
   turns out to be unusable: it was still paid for.
6. **Stop reason.** A refusal, a reply cut off at `max_tokens`, a full context window or a stream that
   ended early each raise their own error. A partial reply is never treated as an answer.

## Settings

```yaml
model:
  model_identifier: claude-sonnet-5-6   # required; the same name on both providers
  max_tokens: 16000
  effort: medium                        # left out: the model's own default
  thinking: adaptive                    # or omitted, which sends no thinking field
  prompt_caching: {enabled: true, time_to_live: 5m}   # or 1h
```

## Prompt caching

It is on by default and uses two markers. The first is on the system prompt and covers the tools and
the system prompt. The second is on the last message and moves forward with the conversation, so
a call made before the cache expires reads what the previous one wrote. It works because nothing before the marker changes:
tools are always in the same order and the history is only ever added to.

## Structured output

An agent's output does not come from here: it is a tool call (see [`agents`](../agents/README.md)).
The one user of `output_schema` is the gate's verifier, whose whole reply must be a JSON verdict.

This package does **not** build SDK clients, run tools or loop.

Exact API: [`docs/contracts/models.md`](../../../docs/contracts/models.md).
