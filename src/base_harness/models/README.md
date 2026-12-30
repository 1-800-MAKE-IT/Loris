# Models

**Job: make every model call, in one place.** Agents, the gate and the eval judge all go through
`ModelClient.call`, so the budget check, cost, events and stop reasons exist once and cannot be
bypassed. This package knows no vendor: a provider does the talking.

Layer 3. It uses the interface of `providers`, the budget of `runtime` and the events of
`observability`.

## What is in here

| File | What it holds |
|---|---|
| `model_settings.py` | `ModelSettings`: model, output limit, effort |
| `model_request.py` | `ModelRequest` and `ModelResponse`: what goes in and what comes out |
| `model_client.py` | `ModelClient`: the one call |

## What happens in one call

1. **Check.** The provider must list the model and accept the effort level. Agents check this when they
   are built, so a wrong name fails before anything is paid for.
2. **Budget.** The run's ledger reserves the call. If a cap is reached, nothing is sent.
3. **Send.** The provider translates the request, streams the reply and translates it back. The SDK
   does the retries.
4. **Usage and cost.** The four token counts of the reply are priced.
5. **Events and ledger.** The call is reported and added to the run's totals, also when the reply
   turns out to be unusable: it was still paid for.
6. **Stop reason.** A refusal, a reply cut off at `max_tokens`, a full context window or a stream that
   ended early each raise their own error. A partial reply is never treated as an answer.

## Settings

```yaml
model:
  model_identifier: claude-sonnet-5-6   # required; one that the provider file lists
  max_tokens: 16000
  effort: medium                        # left out: the model's own default
```

Whether the model reasons, and how its prompt cache works, belong to the provider file.

## Structured output

An agent's output does not come from here: it is a tool call (see [`agents`](../agents/README.md)).
The one user of `output_schema` is the gate's verifier, whose whole reply must be a JSON verdict.

This package does **not** build SDK clients, translate messages, run tools or loop.

Exact API: [`docs/contracts/models.md`](../../../docs/contracts/models.md).
