# Contract: `tools/` and `tool_library/`

Each module's docstring states its rules in full; this page is the public API and the behaviour
other packages rely on.

- `tools/` is layer 3. It imports `errors`, `types`, `config`, `observability`, `langchain_core`
  (`RunnableConfig`), `pydantic` and `anthropic.types`.
- `tool_library/` imports `tools`, `config`, `errors`, `types`, `pydantic` and the standard
  library.

A tool is a **pure function**. It is registered once, bound to an agent by name from the agent's
YAML, and gets its own **configuration object** from that YAML (or from the composition root for
run-time values).

### `tool_definition.py`
```python
class NoConfiguration(HarnessSettings): ...        # for a tool that needs none

@dataclass(frozen=True, slots=True)
class ToolDefinition[ArgumentsT: HarnessDataModel, ConfigurationT: HarnessSettings]:
    name: ToolName                                 # checked with validate_tool_name
    description: str
    arguments_model: type[ArgumentsT]
    configuration_model: type[ConfigurationT]
    function: Callable[[ArgumentsT, ConfigurationT], str | Awaitable[str]]

def tool_description_for(name, description, arguments_model) -> ToolDescription   # Pydantic writes the schema
```
The function returns the text for the model. It raises `ToolExecutionError` for a failure the
model can act on; any other exception ends the run.

### `tool_registry.py`
`ToolRegistry(definitions)`: a repeated name raises `DuplicateToolError`. `get(name)` returns the
definition, or raises `ToolNotRegisteredError` with the registered names in its details.

### `agent_tool.py`
```python
@dataclass(frozen=True, slots=True)
class ToolOutcome:
    content: str
    is_error: bool

class AgentTool(Protocol):
    @property
    def name(self) -> ToolName: ...
    @property
    def tool_description(self) -> ToolDescription: ...
    async def invoke(self, arguments: Mapping[str, object], config: RunnableConfig) -> ToolOutcome: ...

class BoundTool:                                   # the AgentTool of a registered pure function
    def __init__(self, definition: ToolDefinition, configuration: HarnessSettings) -> None

def outcome_for_recoverable_error(error: HarnessError) -> ToolOutcome   # its message and hint
```
The other two implementations are `LoadSkillTool` (skills) and `DelegationTool` (agents).

| What happens in `BoundTool.invoke` | Result |
|---|---|
| Invalid arguments | An error outcome with the feedback text |
| An `async def` function | Awaited; any other function runs in a worker thread, and an awaitable it returns is awaited |
| A `HarnessError` that is `recoverable_by_model` | `outcome_for_recoverable_error(error)` |
| Any other exception | Propagates and ends the run |
| A result that is not text | `ToolError`, before it enters the conversation |

### `validation_feedback.py`
`validate_tool_arguments(arguments, model) -> ModelT | str` validates strictly (nothing is
coerced), or returns the feedback text: one `- <location>: <message>` line per error. This is the
one self-healing rule, for tool arguments and for `emit_output`.

### `tool_binding.py`
`ToolBindingSettings{name, configuration = {}}` is one entry of an agent's `tools` list.
`bind_tools(bindings, registry, *, provided_configurations) -> tuple[BoundTool, ...]` keeps the
order. `provided_configurations` maps a tool's name to the fields only the application knows at run
time, such as a database path. Each agent's YAML gives the others, so two agents can configure one
tool differently.
- The two are validated together, as one configuration object. A field in neither takes the model's
  default, and validation errors propagate raw.
- A field in both raises `ConfigurationError`. `open_harness` checks that every name in
  `provided_configurations` is a registered tool.

### `tool_executor.py`
`execute_tool_calls(calls, tools, *, config, events, scope) -> list[ToolResultBlock]` runs the
calls one after another and returns their blocks in call order; the caller puts all of them into
**one** user message. Each call emits `ToolCallStarted` and `ToolCallCompleted`. An unknown tool
name gives an error block that tells the model to use the tools it was given.

### `__init__.py`
Re-exports exactly: `NoConfiguration`, `ToolDefinition`, `tool_description_for`, `ToolRegistry`,
`ToolOutcome`, `AgentTool`, `BoundTool`, `outcome_for_recoverable_error`,
`validate_tool_arguments`, `ToolBindingSettings`, `bind_tools` and `execute_tool_calls`.

## `tool_library/`

### `sqlite_query.py`
- `SqliteQueryArguments{sql}` and `SqliteQueryConfiguration{database_path, max_rows = 50}`.
- `run_sqlite_query(arguments, configuration) -> str` returns JSON
  `{"columns", "rows", "truncated"}` with at most `max_rows` rows.
- The database is opened read-only, and an allow-list (`set_authorizer`) accepts only what a
  `SELECT` needs: no write, no `ATTACH` or `VACUUM INTO` (they create files), no `PRAGMA` (some
  change SQLite for the whole process) except `data_version`, which full-text search reads.
  R-tree tables cannot be queried: SQLite prepares writes to read them.
- Any `sqlite3.Error` of the query becomes `ToolExecutionError("SQL error: ...")`. A file that is
  missing or not a database is a setup error and propagates raw.
- `SQLITE_QUERY_TOOL` is its definition, named `sqlite_query`.

### `__init__.py`
Re-exports exactly: `SqliteQueryArguments`, `SqliteQueryConfiguration`, `run_sqlite_query`,
`SQLITE_QUERY_TOOL` and `LIBRARY_TOOLS = (SQLITE_QUERY_TOOL,)`.

## Tests
- `unit/tools/test_tools_registry_and_binding.py`: invalid, duplicate and unknown names; the YAML and the
  provided fields make one configuration, in binding order; a field in both; a bad value.
- `unit/tools/test_tools_bound_tool.py`: one test per row of the `invoke` table.
- `unit/tools/test_tools_executor.py`: order, events and durations of two calls; an unknown tool.
- `unit/tool_library/test_sqlite_query.py`: rows and truncation; a relative path and a BLOB; each
  forbidden statement; bad SQL.
