# Types

**Job: name the values that travel through the whole system, and check them once, at the edge.**
A `ThreadId` and a `ToolName` are both text, but the type checker will not let you swap them.

Layer 0. It imports `errors` and nothing else from the library.

## What is in here

| File | What it holds |
|---|---|
| `identifiers.py` | The name and id types, their validation, and `new_thread_id()` |
| `enumerations.py` | `EffortLevel` (`low` to `max`), `StopReason` (why a reply ended) and `TraceVerbosity` (`silent`, `summary`, `full`) |
| `messages.py` | The library's own message format, functions that build messages, and functions that read them |
| `tool_calls.py` | `ToolDescription`, what a model is told about a tool; `ToolCall`; and `tool_calls_in_message`, which reads the calls out of a reply |
| `usage.py` | `TokenUsage`: the four token counts of a model call |
| `immutable_mapping.py` | `ImmutableMapping`, the read-only dictionary behind every dictionary setting |

## Why each exists

- **Identifiers** cost nothing at run time and catch mix-ups in the type check. Names that come
  from a configuration file are also checked against a pattern, so a bad agent, tool or model
  name fails when the file is loaded. A wrong prompt or skill name fails when the agent is built.
- **Messages are plain dictionaries** in the library's own shape, which no vendor decides: text, tool
  calls and tool results. Any LangGraph checkpointer can save them. An assistant message also keeps the
  provider's exact reply, which only that provider reads. The functions here build every user message, so all the tool results of one reply always share a single message.
- **`TokenUsage` keeps four counts apart** (input, cache reads, cache writes and output) because each has its own price. Two usages add up with `+`.
- **`ImmutableMapping`** exists because a frozen Pydantic model still lets you change a dictionary
  inside it. This one cannot be changed.

This package holds values and their checks. It does not load, log or call anything.

Each module's docstring is its exact contract; the overview is in
[`docs/contracts/core.md`](../../../docs/contracts/core.md), section "types/".
