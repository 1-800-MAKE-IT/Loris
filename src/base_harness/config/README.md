# Config

**Job: turn a YAML file into a validated, read-only Python object, or crash.** Every setting in the
system goes through here: workflows, providers, eval suites, tool settings and skill headers.

Layer 1. Every settings model in the library is built on it.

## What is in here

| File | What it holds |
|---|---|
| `settings_base.py` | `HarnessSettings` and `HarnessDataModel`, the two base models |
| `settings_loading.py` | The four loading functions; the only file in the repository that imports `yaml` |
| `frozen_mapping.py` | `FrozenMapping`, the type of every dictionary field |

## The two base models

| Base | Use it for |
|---|---|
| `HarnessSettings` | What people write: configuration files |
| `HarnessDataModel` | What crosses a boundary at run time: tool arguments, agent outputs, metrics |

Both have the same four rules:

| Rule | Effect |
|---|---|
| Strict | `"5"` is not accepted for a number. Text is read as an enum or a path only where the field is one |
| Closed | An unknown key is an error, so a typing mistake cannot be ignored |
| Frozen | No code can change a setting after it is loaded |
| Input hidden | A validation error hides the rejected value, which could be a secret pasted in the wrong place (a provider's `kind` is shown) |

## Loading

```
YAML file ──yaml.safe_load──> plain data ──as JSON──> strict Pydantic model ──> frozen object
                    any problem at any step: the raw error, and the program stops
```

| Function | Loads |
|---|---|
| `load_settings(path, Model)` | A file named by the user |
| `load_packaged_settings(package, name, Model)` | A file shipped inside a package |
| `validate_yaml_text(text, Model)` | YAML text you already have |
| `validate_settings(data, Model)` | Plain data you already have |

There is deliberately no environment interpolation, no override file, no merging and no recovery.
`load_settings` only adds the file's path to the error. One named file is one model.

## Rules when you add a setting

- Write a default once, on its field: `Field(default=..., description=...)`. Nothing repeats it.
- If no value is right for everyone (a model id, a region, a file path), give it no default.
- Never put a credential in a setting. They come from the provider's own credential chain. A YAML
  syntax error quotes the broken line, whatever is on it.

## Watch out for YAML itself

`yaml.safe_load` follows YAML 1.1: a bare `yes`, `on` or `off` is a boolean, `010` is octal, and a
repeated key keeps its last value. Quote a value to keep it as text.

Exact API: [`docs/contracts/core.md`](../../../docs/contracts/core.md), section "config/".
