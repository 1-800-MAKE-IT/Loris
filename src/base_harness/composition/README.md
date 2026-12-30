# Composition

**Job: build everything an application needs from its settings, hand it over, and close it all at
the end.** This is the library's composition root: the one place that decides which concrete
objects are created and in which order. Every other package is given its collaborators and never
builds them.

Layer 6, the top. It may import every package below it, and none of them imports it.

## What is in here

| File | What it holds |
|---|---|
| `runtime_settings.py` | `RuntimeSettings`: the process-level settings, one field per concern |
| `harness.py` | `open_harness`, which opens the collaborators, and `Harness`, which holds them |

## What `open_harness` does

It is an async context manager. Its steps, in order:

1. Sets up process logging.
2. Loads what is only read: prompts, tools, skills. A wrong folder fails here, before anything is
   opened or paid for.
3. Builds the metrics, the event sinks (trace, metrics, and the JSONL file if you set a path) and
   the dispatcher that feeds them.
4. Opens the model provider, then the checkpointer.
5. Yields the `Harness`.

Everything is closed in reverse order, also when a step or your own code raises.

| You pass | Why it is an argument |
|---|---|
| `settings`, `provider_settings` | Two documents, so one workflow runs on any provider |
| `tool_definitions` | Your own tools, added to the library's |
| `provided_tool_configurations` | Tool settings known only at run time, such as a database path |
| `prompt_directories` | Your prompts, searched before the library's |
| `skills_directory` | Your skills folder, or `None` |
| `git_commit` | Your application's commit, recorded with every run, or `None` |

## What you get back

| `Harness` field | Use it to |
|---|---|
| `agent_dependencies` | Construct every agent |
| `root_config(thread_id=..., run_settings=...)` | Start a run, with a new run identifier and a new budget |
| `checkpointer` | Compile your workflow |
| `metrics` | Read usage and cost; `finish_run` returns one run's and forgets it |
| `settings` | Read the runtime settings back |

## The settings

`runtime` is the name the example workflow gives to its `RuntimeSettings` field:

```yaml
runtime:
  checkpointer: {kind: memory}                              # required
  run_budget: {max_model_calls: 60, max_output_tokens: 200000}   # required
  observability: {trace_verbosity: summary}                 # optional
  logging: {level: INFO}                                    # optional
  recursion_limit: 200                                      # optional
```

The checkpointer and the budget are required on purpose: no saver is right for every application,
and a cost cap should be a decision. Each cap inside `run_budget` is optional, and one you leave out is no
limit.

## Know before you use it

- Call `root_config` once per run. Reusing a config shares one budget between runs.
- One harness can serve many runs at once, but the readable trace mixes their lines. For concurrent
  runs, read the JSONL file: every event names its run.
- Open one harness at a time in a process, because logging belongs to the process.

This package does **not** construct agents or workflows. Your application does, in code:
[`composition.py`](https://github.com/1-800-MAKE-IT/base_harness/tree/main/graphs/src/harness_graphs/composition.py) in `base_harness` is the example to copy.

Exact API: [`docs/contracts/agents.md`](../../../docs/contracts/agents.md), section "composition/".
