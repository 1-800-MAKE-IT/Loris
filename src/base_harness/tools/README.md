# Tools

**Job: let a model call your Python functions safely.** This package defines a tool, gives it its
settings, checks what the model sends and turns the result into something the model can read.

Layer 3. Agents run tools through it; the tools the library ships are in
[`tool_library`](../tool_library/README.md).

A tool is a pure function `(arguments, configuration) -> str` (sync or async). The model fills in
the arguments; you supply the configuration, which the model never sees.

## The life of a tool

```
define           →  register       →  bind                →  call
ToolDefinition      ToolRegistry      an agent's YAML       the model asks,
                                      names the tool        the executor runs it
```

| Step | Who does it | What is checked |
|---|---|---|
| Define | You, once | The name fits the API's rules |
| Register | `open_harness`, once per harness | No two tools share a name |
| Bind | Each agent, when it is built | The tool exists and its configuration is valid |
| Call | The model, at run time | The arguments fit the arguments model |

Of the registered tools, an agent can call only those its YAML lists. The library itself adds
`emit_output`, `load_skill` for an agent with skills, and one delegation tool per subagent. Two agents can bind the same tool with different
configurations.

## What is in here

| File | What it holds |
|---|---|
| `tool_definition.py` | `ToolDefinition`, and the function that writes a tool's schema for the API |
| `tool_registry.py` | `ToolRegistry`: every known tool by name |
| `tool_binding.py` | An entry of an agent's `tools` list, and the code that builds its configuration |
| `agent_tool.py` | `AgentTool`, the interface of anything a model can call, and `BoundTool`, a function with its configuration |
| `validation_feedback.py` | Checks arguments and words the mistakes for the model |
| `tool_executor.py` | Runs the calls of one reply, in order, and reports each |

## What happens when a call goes wrong

| What happened | Who hears about it |
|---|---|
| The arguments do not fit | The model: one line per wrong field |
| The function raised `ToolExecutionError` | The model: your message, and the hint |
| The tool name does not exist | The model: use the tools you were given |
| The function raised anything else | You: the run ends with that exception |
| The function returned something other than text | You: `ToolError` |

Calls run one after another, in the order the model asked, without a timeout. A normal function runs
in a worker thread, so it does not block other runs.

## Add a tool

1. Write the arguments as a `HarnessDataModel` and the configuration as a `HarnessSettings`
   (or use `NoConfiguration`).
2. Write the function. Raise `ToolExecutionError` for a failure the model can fix, such as bad
   SQL: it goes back to the model. Any other exception stops the run.
3. Wrap both in a `ToolDefinition`. Its description is what the model reads.
4. Pass the definition to `open_harness(tool_definitions=[...])`. A tool every application needs
   goes in `tool_library` and `LIBRARY_TOOLS` instead.
5. Bind it by name in an agent's YAML, with its configuration if it has one:

   ```yaml
   tools:
     - name: my_tool
       configuration: {max_rows: 20}
   ```

A value known only at run time, such as a database path, goes through
`open_harness(provided_tool_configurations=...)`, and the YAML gives the other fields. Setting the
same field in both places is an error. `tool_library/sqlite_query.py` is the example to copy.

Exact API: [`docs/contracts/tools.md`](../../../docs/contracts/tools.md).
