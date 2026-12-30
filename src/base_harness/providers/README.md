# Providers

**Job: talk to whoever serves the model, and hide how.** The rest of the library talks to one
interface, `ModelProvider`, in the library's own message format. It never knows which service is behind
it, and no vendor's type leaves this package.

Layer 2. Inside the library, only `composition` (which opens a provider) and `models` (which calls it)
may import it.

## Two formats cover every provider

| Format | `kind` | Serves |
|---|---|---|
| Anthropic Messages | `anthropic_messages` | Claude, and local servers such as Ollama |
| Anthropic Messages, through AWS | `bedrock` | Claude on Amazon Bedrock |
| OpenAI Responses | `openai_responses` | OpenAI and DeepSeek |

DeepSeek speaks both. Its config uses the OpenAI one, because its Anthropic one ignores the output
schema that the gate's reviewer needs.

## What is in here

| File | What it holds |
|---|---|
| `model_provider.py` | `ModelProvider`, the interface: one method, `complete` |
| `completion.py` | `CompletionRequest` and `CompletionReply`: what crosses it |
| `model_table.py` | What each model is called, can do and costs, and the one cost formula |
| `provider_settings.py`, `connection_settings.py` | The YAML of each provider, and how a key is read |
| `provider_factory.py` | Builds the provider the YAML names |
| `anthropic_messages_provider.py`, `bedrock_provider.py` | The two providers of the Messages format |
| `anthropic_requests.py`, `anthropic_replies.py`, `anthropic_call.py` | That format: write, read, call |
| `openai_responses_provider.py` | The provider of the Responses format |
| `openai_requests.py`, `openai_replies.py` | That format: write and read |
| `sdk_errors.py`, `bedrock_errors.py` | Turn SDK and AWS failures into the library's errors |

Each provider holds one official SDK client, `anthropic` or `openai`. Nothing outside this package
builds one.

## Choose a provider

The provider is chosen by its own YAML file. Copy one from `coding/src/coding_harness/configs/providers/`: `anthropic`,
`bedrock`, `openai`, `deepseek` or `local`. There is no default: nobody should pay a provider they did
not pick.

```yaml
provider:
  kind: openai_responses
  name: openai                                  # shown in events and errors
  base_url: https://api.openai.com/v1           # where the key and the requests are sent
  api_key_environment_variable: OPENAI_API_KEY  # a name, never a key; null for a local server
  models:
    - model_identifier: gpt-6-2-sol             # what agent settings write
      wire_name: gpt-6.2-sol                    # what the provider calls it
      reasoning: true
      effort_levels: [low, medium, high, xhigh]
      price: {input_per_million: 2.0, output_per_million: 10.0, cache_read_per_million: 0.1, cache_write_per_million: 2.5}
```

Then name its models in your workflow's agent settings. A model the file does not list, or an effort
level it does not accept, fails when the agent is built.

- **Credentials** never go in the file. Each provider reads only the variable its file names, and sends
  the key only to the `base_url` in the same file, so one company's key is never sent to another. Bedrock uses AWS's own credential chain. A missing key fails
  when the provider is opened; missing AWS credentials fail at the first call.
- **Another server** is another `base_url`: a company gateway, or `http://localhost:11434` for Ollama.
- **Prices** are listed per model. Without one, costs show as unknown, and a run with a cost cap
  refuses to call that model.
- **Prompt caching** on Claude is `cache_lifetime`: `5m` unless you change it, `1h`, or `null` for none.
- **Retries and timeouts** are the SDK's own, set in the same file: 2 retries, 10 seconds to
  connect and 600 seconds for each wait for data, unless you change them. A reply that keeps
  streaming has no time limit.

## Why the exact reply is kept

A model's reasoning is encrypted or signed, and its provider expects it back unchanged. So an assistant
message holds two things: the library's own blocks, and the reply exactly as it came. The same provider
gets the second; any other gets the first, without the reasoning.

## Known limits

- A model has one price here. Claude Haiku 5.5 costs five times more for prompts over 100,000 tokens,
  and OpenAI charges more over 272,000, so costs are underestimated there.
- Only the Anthropic API has been used with real calls so far. The others are tested against the fake
  server, which checks the rules we know of.

## Add a provider

- It speaks one of the two formats: write a YAML file. No code.
- It speaks another: write a class with `complete`, its settings with a new `kind`, and a case in
  `provider_factory.py`. Nothing outside this package changes.

Exact API: [`docs/contracts/providers.md`](../../../docs/contracts/providers.md).
