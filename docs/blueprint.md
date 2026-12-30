# Design decisions

Why the library is built the way it is. `docs/architecture.md` explains how it works,
`src/base_harness/README.md` maps the packages and their layers, and `docs/contracts/` has the
exact API. Change a decision here in the same commit as the code that changes it.

## Agents
| Decision | Reason |
|---|---|
| One simple state per agent. One invocation is one task and gives one validated output; there are no turns. A subagent is a separate compiled graph with its own state. | Agents are building blocks for workflows, not chatbots. |
| One `AgentLoop` serves three thin classes. A gated agent is the same loop plus one node; a supervisor is the same loop plus delegation tools, over any agent. | Composition: the four agents differ only in what is injected. |
| Agents are constructed in code by the composition root, which injects subagents, output models and dependencies. Settings are flat YAML. | No factory, no agent tree to validate, no import strings in configuration. |
| Structured output is an `emit_output` tool with `tool_choice: auto`, plus a reminder when the model stops without calling it. | Current Claude models reject a forced `tool_choice`, and a mistake must be able to heal itself. |
| One cap, `max_model_calls`, bounds every self-healing retry. | Separate counters per kind of failure add states, not safety. |
| The gate verifier is one single model call with structured output, once per invocation: no tools, no loop. The eval judge, in contrast, is a `ReactAgent`. | A second opinion, at a known cost: a reviewing agent would multiply calls and states. |
| Tool calls run one after another, in call order, without timeouts. | Simple and predictable traces and budgets. |

## Models and providers
| Decision | Reason |
|---|---|
| The library has its own message format, and each `ModelProvider` translates at the edge: one request in, one reply out. | Agents, tools and saved conversations do not change when the vendor does. |
| Two wire formats: Anthropic Messages (Claude, Bedrock, local servers) and OpenAI Responses (OpenAI, DeepSeek). | They cover every provider we want. OpenAI's older Chat Completions cannot combine tools with reasoning on current models. |
| Each assistant message keeps the provider's exact reply beside our blocks, and only that provider reads it. | Reasoning must be sent back unchanged, and a changed byte loses the cache. |
| The vendors' SDKs make the calls; no LangChain chat models. | LangChain's DeepSeek class drops the reasoning that DeepSeek requires on the next request. |
| One table of models per provider file: wire name, price, effort levels, reasoning. An unlisted model or effort level is refused when the agent is built. | Facts about a model live in one place, and a wrong name costs nothing. |
| A provider file names the address and the environment variable of its key, and nothing else is read from the environment. | Left alone, an SDK would send one company's key to another. |
| There is no default provider: every command that calls a model needs a provider config. | No spending on a provider nobody chose. |
| Model ids are neutral outside `providers/`. | An agent YAML does not depend on where a model is served. |
| The SDK does the retries. There is no retry loop, refusal fallback or simulation mode of our own. | Out of the box is enough. |
| Prices are part of the provider's model table. A run with a cost cap refuses an unpriced model before calling it. | Prices differ per provider, and a cap that cannot be enforced is not a cap. |
| Two cache breakpoints: the last system block, and the last block of the last message. Tools are sorted by name, `emit_output` last. | The top-level `cache_control` field fails on bedrock-runtime, and a stable prefix is what makes the cache hit. |
| History is append-only and holds plain dicts. | Edited history invalidates thinking blocks and the cache; plain dicts serialise in every checkpointer. |
| Reminders and gate feedback are user turns or tool results, not system messages. | It works on every model and endpoint. |

## Configuration, errors and running
| Decision | Reason |
|---|---|
| Config is load-and-crash: `yaml.safe_load`, then strict Pydantic validation, with raw errors. | Rigid edges and no fault tolerance: a wrong config must never run. |
| Every library error is in one catalogue with a stable code and a hint. | Errors are read by people, by models (as feedback) and by code that watches the events. |
| Overrides, the run budget and the agent path travel in `RunnableConfig` as one frozen `RunContext`. One `RunBudgetLedger` object per run. | One cascade, with a constant `thread_id` and nothing mutated. |
| Prompt versions live in a committed manifest, written by `record` and checked read-only by the pre-commit hook. | A version is tied to its commit, and no hook changes a commit. |
| Metrics are kept per process and per run; a run's part is removed with `finish_run`. | Production needs totals without unbounded memory. |

## What is built from scratch
The error catalogue, the custom types, observability and prompt versioning, because extending
them is the point. Everything else uses what exists: the standard library, Jinja, LangGraph and
its savers, `patch_config`, Pydantic's JSON schemas and the SDK's streaming.
