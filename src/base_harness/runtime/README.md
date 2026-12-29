# Runtime

**Job: carry everything that belongs to one run, unchanged, to every agent and subagent in it.**
That is the thread, the run identifier, the overrides for this run and the one shared budget.

Layer 2. Applications start a run with it (through `Harness.root_config`), and agents, tools and the
model client read it.

## What is in here

| File | What it holds |
|---|---|
| `run_context.py` | `RunContext`, the frozen object that travels, and `read_run_context` |
| `runnable_config.py` | Builds a run's root config and derives each agent's own config from it |
| `run_settings.py` | `RunSettings`: overrides, a label and tags for one run |
| `run_budget_settings.py` | `RunBudgetSettings`: the four caps |
| `run_budget_ledger.py` | `RunBudgetLedger`: counts what the run has used and refuses the next call |

## The cascade

LangGraph already passes a `RunnableConfig` to every node. The library puts one `RunContext` in it.

```
root_config ── thread T, run R, path ()                     ┐
   └─ analyst ── thread T, run R, path (analyst)            ├─ the same overrides object,
        └─ sql_analyst ── thread T, run R, path (analyst,   ┘  the same budget object
                                                sql_analyst)
```

Each agent makes a copy with its own name added to the path. Nothing changes a config in place, and
a `thread_id` that was changed on the way down is an error.

## Overrides for one run

```python
RunSettings(
    run_label="cheap test",
    default_overrides=AgentRuntimeOverrides(model_identifier="claude-haiku-5-5"),
    agent_overrides={"reporter": AgentRuntimeOverrides(effort=EffortLevel.HIGH)},
)
```

An agent can have its model, its effort and its call cap overridden. Its own entry wins over the
default, field by field. The gate's verifier takes no overrides: the reviewer should not change
because you made the author cheaper.

## The budget

| Cap | Counts |
|---|---|
| `max_model_calls` | Every call of every agent, subagent, gate and judge in the run |
| `max_input_tokens` | All input, cache reads and writes included |
| `max_output_tokens` | All output |
| `max_estimated_cost` | Dollars, from the provider's price list |

The ledger is asked **before** each call and refuses it once a cap has been reached, with
`ModelBudgetExceededError`. What a call uses is known only afterwards, so the last call can pass a
token or cost cap by its own size. With a cost cap set, a model without a price is refused: a cap
that cannot be measured is not a cap.

A `max_model_calls` also exists on each agent. That one stops a single agent going round in
circles; this one limits the whole run.

Exact API: [`docs/contracts/runtime.md`](../../../docs/contracts/runtime.md).
