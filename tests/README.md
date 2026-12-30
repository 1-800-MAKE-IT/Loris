# Tests

**Job: prove that the library does what its contracts say, without calling a real model.** The
example workflow and the evals have their own tests, in `graphs/tests` and `evals/tests`.

```
uv run python -m pytest                       # everything, the examples included
uv run python -m pytest tests/unit/tools      # one package
```

## What is in here

| Folder | What it covers | How |
|---|---|---|
| `unit/` | One package at a time: rules, edge cases, error messages | Plain function calls, one folder per package |
| `integration/` | Whole agents and model calls | Real LangGraph, real SDK, real HTTP to the fake model server |
| `architecture/` | The shape of the code | Reads every source file |

### Integration, by folder

| Folder | What it proves |
|---|---|
| `agents/` | The loop, the gate, supervisors, overrides, cancelling, and resuming from a SQLite file |
| `composition/` | `open_harness` wires and closes everything. **The shortest complete example** |
| `models/` | One call: usage, cost, retries, and every way it can fail. The exact requests of one run, recorded for each surface |
| `prompts/` | The version commands in real git repositories |
| `providers/` | One round trip per endpoint: Anthropic, Bedrock Mantle, Bedrock Runtime and OpenAI Responses |
| `testing/` | The fake server and the safety net themselves |

### Architecture

These tests fail when a package imports from a higher layer, when a file passes 200 lines, or when a
file does not start with a docstring of at least 8 lines, its contract. They also
keep some imports in one place, such as `yaml` in `config`. A new package must be added to their layer table first.

## A normal test run cannot spend money

The root `conftest.py` replaces the credentials with fake ones for the whole session, and a client
without an address calls a local port where nothing listens. Never weaken it. A live mode
(`BASE_HARNESS_LIVE_TESTS=1`) leaves this out for tests marked `live`; there are none today.

## Write a test

- One sharp test per behaviour. If another test would fail for the same reason, do not add it.
- Test our rules, not Python, Pydantic or the SDK.
- Script the model with `FakeModelServer` rather than replacing our own code with a mock.
- End with `server.journal.assert_no_failures()`, so a request the API would refuse fails the test.

How the fake server works: [`testing`](../src/base_harness/testing/README.md). Exact rules:
[`docs/contracts/testing.md`](../docs/contracts/testing.md).
