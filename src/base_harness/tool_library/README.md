# Tool library

**Job: hold the tools the library ships, ready to bind to any agent by name.** The machinery that
defines, binds and runs tools is in [`tools`](../tools/README.md).

Layer 3. `open_harness` registers everything in `LIBRARY_TOOLS`. An agent still gets a tool only if
its YAML asks for it.

| File | Tool | What it does |
|---|---|---|
| `sqlite_query.py` | `sqlite_query` | Runs one read-only SQL query on a SQLite file |

It is also the example to copy when you write a tool: arguments model, configuration model, pure
function, definition.

## `sqlite_query`

| Part | Fields |
|---|---|
| The model supplies | `sql`: one read-only statement |
| You configure | `database_path` (required) and `max_rows` (50 by default) |
| It returns | JSON with `columns`, `rows` and `truncated` |

```yaml
tools:
  - name: sqlite_query
    configuration: {max_rows: 20}
```

The database path is usually known only when the program runs. Pass it through
`provided_tool_configurations` of `open_harness`, as the example workflow does.

### What stops the model doing harm

The SQL is written by a model, so it is not trusted.

1. The file is opened **read-only**.
2. SQLite itself asks an **allow-list** before each action, and only what a `SELECT` needs passes.
   This also stops `ATTACH` and `VACUUM INTO`, which could create other files, and `PRAGMA`,
   which could change settings (reading the schema works through `sqlite_master`). R-tree tables
   cannot be queried.
3. At most `max_rows` rows come back, and `truncated` tells the model there were more.

What it does not do: limit the size of a single value, or stop a slow query. Point it at a database
whose values fit in a prompt.

### When it fails

Bad or forbidden SQL goes back to the model as an error it can fix. A file that is missing or is not
a database is your mistake, not the model's, so it stops the run.

Exact API: [`docs/contracts/tools.md`](../../../docs/contracts/tools.md), section "tool_library/".
