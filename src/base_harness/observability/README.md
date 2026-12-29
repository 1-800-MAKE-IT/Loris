# Observability

**Job: show what the agents did, what it cost and where it went wrong, without the agents knowing
who is watching.** Agents, tools and the model client emit typed events. Three listeners turn them
into a readable trace, numbers and a file.

Layer 2.

```
agent, gate ─┐                             ┌─→ TraceLoggingSink   readable lines
model call  ─┼─ event ─→ EventDispatcher ──┼─→ MetricsRegistry    totals per run and per process
tool call   ─┘                             └─→ JsonlEventSink     one JSON line per event
```

## What is in here

| File | What it holds |
|---|---|
| `events.py`, `agent_events.py`, `call_events.py`, `event_scope.py` | The ten events, and who emitted them |
| `event_dispatcher.py` | Passes each event to every listener, and shortens previews |
| `trace_sink.py`, `trace_formatting.py`, `trace_wording.py` | The readable trace |
| `metrics_registry.py`, `metrics_accumulator.py`, `metrics_snapshot.py` | The numbers |
| `jsonl_event_sink.py` | The event file |
| `logging_configuration.py` | Python logging: console, file, levels, colours |
| `observability_settings.py` | The settings |

## The events

| About | Events |
|---|---|
| An agent's task | started, finished |
| A model call | started, completed, failed |
| A tool call | started, completed |
| An output | rejected, accepted |
| The gate | its verdict |

Each one names its thread, its run and the path of the agent (`analyst/sql_analyst`), so you can
always tell whose it is.

## The trace

Subagents are indented under their supervisor. This is a real run, shortened:

```
> Entering agent analyst (supervisor) [thread 1aed…] prompts: react_agent_system@v2#2e07e1e0f986
  Invoking: `delegate_to_sql_analyst`
  > Entering agent sql_analyst (react) [thread 1aed…] prompts: sql_analyst_system@v2#5caa8474727f
    Invoking: `sqlite_query`
    Tool result `sqlite_query` (3 ms)
  < Finished agent sql_analyst: succeeded | 4 model calls | in 7069 / out 1386 | 7.3 s
  Tool result `delegate_to_sql_analyst` (7315 ms)
< Finished agent analyst: succeeded | 2 model calls | in 2668 / out 371 | 10.6 s
```

| `trace_verbosity` | Shows |
|---|---|
| `silent` | Nothing |
| `summary` | The lines above, rejected outputs, gate verdicts and every failure |
| `full` | Also each model call, and previews of tasks, text, arguments and results |

## The metrics

They are always on. A snapshot has tokens, calls, failures, latency and cost per model; runs and
calls per agent; calls, failures and time per tool; and how often outputs were rejected and the gate
approved. `harness.metrics.snapshot()` gives the process. `harness.metrics.finish_run(run_identifier)`
gives one run and forgets it; the identifier is `read_run_context(config).run_identifier`. A program that runs for long should call `finish_run` for every run, failed ones
too, or their entries stay in memory.

If one call has no price, the total cost is reported as unknown, not as too low.

## Settings

Under `runtime` in the workflow's YAML. The defaults are `summary`, 400 characters, `INFO`, and no
files:

```yaml
runtime:
  observability:
    trace_verbosity: full          # silent, summary or full
    max_preview_characters: 400
    jsonl_event_path: events.jsonl
  logging:
    level: INFO
    log_file_path: run.log
```

- A `level` above `INFO` hides the whole trace, failures included.
- The JSONL file gets previews of text and arguments at every verbosity, and the trace at `full`. Treat
  both as sensitive if the data is.
- A sink that fails is logged and never stops a run.

## Add an event

Define it in `agent_events.py` or `call_events.py`, add it to `HarnessEvent` in `events.py`, and
give it its wording in `trace_wording.py`.

Exact API: [`docs/contracts/observability.md`](../../../docs/contracts/observability.md).
