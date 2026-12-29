# Providers

**Job: connect to wherever Claude is served, and hide the differences.** The rest of the library
talks to one interface, `ModelProvider`, and never knows which service is behind it.

Layer 2. Inside the library, only `composition` (which opens a provider) and `models` (which calls it) may import it.

## What is in here

| File | What it holds |
|---|---|
| `model_provider.py` | `ModelProvider`, the interface |
| `anthropic_provider.py` | The Anthropic API |
| `bedrock_provider.py` | Amazon Bedrock, through either of its endpoints |
| `bedrock_errors.py` | Recognises AWS credential problems |
| `provider_settings.py` | The YAML of each provider |
| `provider_factory.py` | Builds the provider the YAML names |
| `model_pricing.py` | Prices, and the one cost formula |

Each provider holds one official `anthropic` SDK client. Nothing outside this package builds one.

## What a provider hides

| Difference | Anthropic API | Amazon Bedrock |
|---|---|---|
| Model name sent | `claude-sonnet-5-6` | A prefix and the name, such as `global.anthropic.claude-sonnet-5-6`, or your own entry in `model_identifier_overrides` |
| Credentials | `ANTHROPIC_API_KEY` or an `ant auth login` profile | The AWS credential chain, or a Bedrock API key |
| You must choose | Nothing | Region, endpoint (`runtime` or `mantle`) and model prefix |

Everywhere else a model is a neutral id such as `claude-opus-5-5`, so the same workflow YAML runs on
either service.

## Choose a provider

The provider is chosen by its own YAML file. Copy one from `graphs/configs/providers/`. There is no
default: nobody should pay a provider they did not pick.

- **Credentials** never go in the file. They come from the SDK's or AWS's own credential chain.
  Missing Anthropic credentials fail when the provider is opened; Bedrock's fail at the first call.
- **Prices** are listed per model in the file. Without them costs show as unknown, and a run with a
  cost cap refuses to call an unpriced model.
- **Retries and timeouts** are the SDK's own, set in the same file: 2 retries, 10 seconds to
  connect and 600 seconds for each wait for data, unless you change them. A reply that keeps
  streaming has no time limit.

One known limit: a model has one price here. Claude Haiku 5.5 costs five times more for prompts over
100,000 tokens, so its cost is underestimated there.

Only the Anthropic API has been used with real calls so far. Bedrock is tested against the fake
server, on both endpoints.

Exact API: [`docs/contracts/providers.md`](../../../docs/contracts/providers.md).
