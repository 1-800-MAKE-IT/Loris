# Errors

**Job: give every failure the library detects one class, one stable code and one useful hint.**
An error here has three readers: the person at the terminal, the model (which can fix some of its
own mistakes) and the code that watches the logs.

Layer 0. It imports only the standard library, so every package can raise from it.

## What is in here

| File | What it holds |
|---|---|
| `base_error.py` | `HarnessError`, the base of them all |
| `error_codes.py` | `ErrorCode`: the 26 codes, such as `model.refused` |
| `error_catalogue.py` | `ERROR_CATALOGUE`: a read-only map from each code to its class |
| `configuration_errors.py` | A configuration problem the library itself detects |
| `prompt_errors.py` | A prompt that is missing, cannot be rendered, or has a broken version file |
| `skill_errors.py` | A skill that is missing or badly formed |
| `tool_errors.py` | A tool that is unknown, duplicated or failed |
| `model_errors.py` | Everything that can go wrong with a model call |
| `agent_errors.py` | An agent that reached its call cap |

## What an error carries

| Part | Example |
|---|---|
| `error_code` | `model.budget_exceeded`, which never changes, so logs can be searched for it |
| `message` | What happened |
| `hint` | What to do about it |
| `details` | Facts such as `{"cap": "max_model_calls", "limit": 60}` |

`str(error)` is one line for logs. `render()` is the version the command-line tools print, with the
hint and the details.

## The one decision that matters: can the model fix it?

`recoverable_by_model` is a class attribute that decides what happens next.

| Value | What happens | Classes |
|---|---|---|
| `True` | The message and hint go back to the model as an error tool result, and the run goes on | `ToolExecutionError`, `ModelOutputTruncatedError`, `AgentIterationLimitError` |
| `False` | The error propagates and ends the run | Every other class |

An ordinary exception from your own tool, such as a `ValueError`, also ends the run. Raise
`ToolExecutionError` when the model should hear about it.

`ModelOutputTruncatedError` and `AgentIterationLimitError` help only a supervisor: when its subagent fails with one of them, it can delegate a
smaller task. In an agent that nobody supervises they end the run like any other error.

## What is not in the catalogue

Mistakes in configuration files and in code keep their raw Python, YAML or Pydantic error.
Wrapping them would hide the line that says what is wrong.

## Add an error

1. Add a member to `ErrorCode`. Never rename or reuse an old one.
2. Add the class to its area's module, with its code and a hint that says what to do.
3. Add it to `ERROR_CATALOGUE`, to the table in the contract, and to the tests that pin the codes.

Exact API: [`docs/contracts/core.md`](../../../docs/contracts/core.md), section "errors/".
