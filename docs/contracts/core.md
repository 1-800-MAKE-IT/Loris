# Contracts: `errors/`, `types/`, `config/`

---

## errors/ (layer 0, standard library only)

### The 26 classes and codes

| Module | Class (base) | `error_code` | `recoverable_by_model` |
|---|---|---|---|
| configuration_errors | `ConfigurationError(HarnessError)` | `configuration.invalid` | False |
| prompt_errors | `PromptError(HarnessError)` | `prompt.error` | False |
| prompt_errors | `PromptNotFoundError(PromptError)` | `prompt.not_found` | False |
| prompt_errors | `PromptRenderError(PromptError)` | `prompt.render_failed` | False |
| prompt_errors | `PromptManifestError(PromptError)` | `prompt.manifest_invalid` | False |
| skill_errors | `SkillError(HarnessError)` | `skill.error` | False |
| skill_errors | `SkillNotFoundError(SkillError)` | `skill.not_found` | False |
| skill_errors | `SkillFormatError(SkillError)` | `skill.format_invalid` | False |
| tool_errors | `ToolError(HarnessError)` | `tool.error` | False |
| tool_errors | `ToolNotRegisteredError(ToolError)` | `tool.not_registered` | False |
| tool_errors | `DuplicateToolError(ToolError)` | `tool.duplicate` | False |
| tool_errors | `ToolExecutionError(ToolError)` | `tool.execution_failed` | **True** |
| model_errors | `ModelError(HarnessError)` and its 11 subclasses, listed below | `model.*` | only `ModelOutputTruncatedError` is **True** |
| agent_errors | `AgentError(HarnessError)` | `agent.error` | False |
| agent_errors | `AgentIterationLimitError(AgentError)` | `agent.iteration_limit_exceeded` | **True** |
| agent_errors | `AgentReviewFailedError(AgentError)` | `agent.review_failed` | **True** |

The model classes are `ModelError`, `ModelAuthenticationError`, `ModelNotFoundError`,
`ModelRequestInvalidError`, `ModelRateLimitError`, `ModelOverloadedError`,
`ModelConnectionError`, `ModelRefusalError`, `ModelOutputTruncatedError`,
`ModelResponseInvalidError`, `ModelBudgetExceededError` and `ModelContextWindowExceededError`.
`model_errors.py` says when each is raised.

The code strings are public identifiers in logs and events: changing one breaks its
readers.

### Files
- `base_error.py`: `HarnessError(message, *, hint=None, details=None)`. `hint` falls back to the
  class's `default_hint`; `details` is a copy. `str(error)` is `[<code>] <message>`, and
  `render()` is the terminal form with the hint and the details. A class without an `error_code`
  cannot be instantiated. A member package subclasses it with its own code enum.
- `error_codes.py`: `ErrorCode`, the 26 codes in table order.
- `error_catalogue.py`: `ERROR_CATALOGUE`, a read-only map from every code to its class.
- One module per area, as in the table. A subclass sets only `error_code`, `default_hint` and
  `recoverable_by_model`.

**Recoverable errors.** When `recoverable_by_model` is True, the message and hint become an error
tool result, so the hint speaks to the model first: what to do differently in the next call. Every
other error propagates and ends the run.

LangGraph's recursion limit is only a backstop above `max_model_calls`; its own exception is not
translated.

### Tests (`tests/unit/errors/`)
- `test_errors_base_error.py`: `str` and `render`; the default hint; copied details;
  `HarnessError` itself cannot be raised.
- `test_errors_catalogue.py`: every code maps to one class and every class appears; the code
  strings are pinned.
- `test_errors_recoverable.py`: the recoverable set is pinned.

---

## types/ (layer 0)

| Module | Holds |
|---|---|
| `enumerations.py` | `EffortLevel`, `StopReason`, `TraceVerbosity` |
| `identifiers.py` | the name and identifier types, their Pydantic fields and `validate_*` functions (`ConfigurationError`) |
| `immutable_mapping.py` | `ImmutableMapping`, the read-only mapping behind `FrozenMapping` |
| `messages.py` | the library's own message format, its constructors and readers |
| `tool_calls.py` | `ToolCall`, `tool_calls_in_message` and `ToolDescription` |
| `usage.py` | `TokenUsage` and its dict form |

**The message format.** Plain dicts, so every checkpointer can store them. No vendor's type is used.
```python
class TextBlock(TypedDict):        # {"type": "text", "text"}
class ToolCallBlock(TypedDict):    # {"type": "tool_call", "tool_call_identifier", "tool_name", "arguments"}; arguments: an object, or the text of what is not one
class ToolResultBlock(TypedDict):  # {"type": "tool_result", "tool_call_identifier", "content", "is_error"}

class NativeReply(TypedDict):
    provider_name: str
    content: list[dict[str, object]]      # the provider's reply, exactly as received

class UserMessage(TypedDict):       # role "user", content: text and tool result blocks
class AssistantMessage(TypedDict):  # role "assistant", content: text and tool call blocks, native_reply
```
The library reads only the blocks. `native_reply` belongs to the provider that wrote it: that provider
sends it back untouched, which keeps the model's reasoning and the prompt cache. Nothing else reads it.

**`ToolDescription`** is `{name, description, input_schema}`: what a model is told about a tool.

**`StopReason`** is `COMPLETED`, `TOOL_CALLS`, `TRUNCATED`, `REFUSED` or `CONTEXT_WINDOW_EXCEEDED`.

**`TokenUsage`** has four counts that never overlap: `input_tokens` (uncached), `cache_read_input_tokens`,
`cache_write_input_tokens` and `output_tokens`.

Each module's docstring is its exact contract.

Tests (`tests/unit/types/`): one file per module, one test per behaviour its docstring lists.
They never test Python, Pydantic or the standard library, nor the same rule twice.

---

## config/ (layer 1): load and crash

- `settings_base.py`: `HarnessSettings` and `HarnessDataModel`, both strict, frozen,
  `extra="forbid"` and `hide_input_in_errors=True`. The last flag keeps a `ValidationError` from
  printing the rejected value, which may be a secret pasted into the wrong field (the one exception
  is the tag of a union, such as a provider's `kind`). A default is
  written once, as `Field(default=..., description=...)`; a mapping default is
  `Field(default_factory=ImmutableMapping, ...)`.
- `frozen_mapping.py`: `FrozenMapping[K, V]`, the type of every mapping field. It accepts a `dict`
  or an `ImmutableMapping`, stores an `ImmutableMapping`, and dumps a plain dict.
- `settings_loading.py`: the only module that imports `yaml`, with four functions and no
  try/except:

```python
def validate_settings(data: object, settings_type: type[SettingsT]) -> SettingsT:
    return settings_type.model_validate_json(json.dumps(data), strict=True)

def validate_yaml_text(text: str, settings_type: type[SettingsT]) -> SettingsT:
    return validate_settings(yaml.safe_load(text), settings_type)

def load_settings(path: Path, settings_type: type[SettingsT]) -> SettingsT:
    return validate_yaml_text(path.read_text(encoding="utf-8"), settings_type)

def load_packaged_settings(package: str, resource_name: str,
                           settings_type: type[SettingsT]) -> SettingsT:
    text = importlib.resources.files(package).joinpath(resource_name).read_text(encoding="utf-8")
    return validate_yaml_text(text, settings_type)
```

The docstring states:
- that every error propagates raw, for example: read errors (`FileNotFoundError`,
  `PermissionError`, `UnicodeDecodeError`), package import errors (`ModuleNotFoundError`),
  `yaml.YAMLError`, `TypeError` (from `json.dumps`, for example a YAML date) and
  `pydantic.ValidationError`;
- that strict JSON mode accepts a string for an enum or `Path` and an array for a tuple,
  an integer for a float, and rejects any other type mismatch;
- that `yaml.safe_load` follows YAML 1.1 and is used as is: `yes`/`on`/`off` load as
  booleans, `010` as octal, `1:30` as sexagesimal, a repeated key keeps its last value,
  and `json.dumps` turns non-string keys into strings. Quote a value to keep it a string.

A YAML error quotes the offending line, so a YAML file never holds a secret.

The package re-exports `HarnessSettings`, `HarnessDataModel`, `FrozenMapping`, `ImmutableMapping`,
`validate_settings`, `validate_yaml_text`, `load_settings` and `load_packaged_settings`.

### Tests (`tests/unit/config/`)
- `test_config_settings_loading.py`: a valid file (UTF-8, an enum, a tuple) loads; both bases are
  strict, frozen, closed and never print the rejected value; a wrong value in a file raises the raw
  `ValidationError`; a missing file raises `FileNotFoundError`; a packaged
  resource loads; a YAML tag that would run code is refused.
- `test_config_frozen_mapping_fields.py`: `FrozenMapping` as a model field: what it accepts, what
  it stores, how it dumps, and its JSON schema.
