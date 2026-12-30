# Checkpointing

**Job: open the place where LangGraph saves a run's progress, and close it at the end.** A saved run
that failed can continue where it stopped, without paying again for the finished steps.

Layer 2. `open_harness` opens the saver, and your workflow is compiled with it.

## What is in here

| File | What it holds |
|---|---|
| `checkpointer_settings.py` | `CheckpointerSettings`: which kind, and the file for SQLite |
| `checkpointer_factory.py` | `open_checkpointer`: opens the kind you chose |

The savers themselves are LangGraph's own.

## The three kinds

| `kind` | Where progress is kept | Use it when |
|---|---|---|
| `none` | Nowhere | A failed run can simply start again |
| `memory` | In the process, gone when it ends | Tests, examples, inspecting state while running |
| `sqlite` | In a file | A run must survive a crash or a restart |

```yaml
checkpointer: {kind: sqlite, sqlite_path: runs/checkpoints.sqlite}
```

There is no default. `sqlite_path` is required for `sqlite` and refused for the others. A relative
path starts at the current folder, and the parent folder is created for you.

## Resume a run that failed

Open the same file, build a config on the **same** `thread_id`, and pass `None` as the input:

```python
config = harness.root_config(thread_id=the_same_thread_id, run_settings=RunSettings())
await workflow.ainvoke(None, config)
```

- Finished nodes and finished model calls are not repeated. An agent that stopped halfway continues
  its own conversation.
- If the run stopped while it was running the tool calls of a reply, **all** of that reply's tools
  run again. A tool with side effects must tolerate that. A finished delegation is read back instead.
- Keep the prompts, tools, skills and YAML as they were: the conversation goes on, and a model can
  reject a changed system prompt or tool list.
- The resumed run gets a new run identifier and a new budget. An agent's own call count carries on, so
  one that failed at its `max_model_calls` needs a higher cap to continue. Give it as an override
  for the run, in `RunSettings`.

## Know before you use it

- The file holds whole conversations in plain text. Keep it out of git.
- Open only files your own application wrote: LangGraph can rebuild Python objects from them.
- This is progress, not long-term memory: a new question starts with an empty conversation. The
  "Memory" section of [`src/README.md`](../../README.md) explains the difference.

Exact API: [`docs/contracts/runtime.md`](../../../docs/contracts/runtime.md), section
"checkpointing/".
