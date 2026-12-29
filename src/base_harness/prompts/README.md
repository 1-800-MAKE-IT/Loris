# Prompts and prompt versions

**Job: find prompt files, fill in their variables, and record exactly which version of each prompt a
run used.** When a score or an answer changes, you can tell whether a prompt changed with it.

Layer 3. Agents render their system prompts here when they are built, and the gate renders its
review message during the run. The library's own prompts are in
[`prompt_templates`](../prompt_templates/README.md).

## What is in here

| File | What it holds |
|---|---|
| `prompt_library.py` | `PromptLibrary`: finds a template and renders it |
| `rendered_prompt.py` | The finished text with its version label |
| `fingerprinting.py` | The hash of a template and everything it includes |
| `version_manifest.py` | Reads and writes `prompt_versions.json` |
| `versioning.py` | Decides the next version from the last commit |
| `versioning_cli.py` | The `base-harness-prompts` command |

## Finding and rendering

A prompt is a Jinja file, `<name>.md.j2`, in a prompts directory. Shared pieces live in that
directory's `fragments/` and are pulled in with `{% include "fragments/<file>.md.j2" %}`. The
application's directories are searched before the library's, so a file with the same name replaces
the library's. Give your folders to `open_harness(prompt_directories=[...])`.

An agent's system prompt gets `agent_name`, `description`, `skills_index` and the
`prompt_variables` of its YAML. An agent with skills needs `{{ skills_index }}` in its prompt, or
it is never told which skills it has. A variable that is not supplied raises an error; it never
becomes an empty gap in the text.

## Versions

Each directory has a `prompt_versions.json` that gives every template a number and a fingerprint.
Git ties that number to a commit.

```
react_agent_system@v3#abcdef123456
        name       version  fingerprint          + "+dirty" when the files differ from the record
```

| Label | Meaning |
|---|---|
| `name@v3#...` | Exactly the recorded version 3 |
| `name@v3#...+dirty` | Edited since version 3 was recorded |
| `name@unversioned#...` | Never recorded |

The labels go with every run: in the trace, the JSONL file, the metrics, each `AgentResult` and the
eval report.

The version goes up when the template or one of its fragments changes, and it counts from the last
commit: editing a prompt five times before you commit is still one new version. A changed
line ending is not a change.

## Add or change a prompt

1. Edit the template.
2. Record its new version, then commit the template and `prompt_versions.json` together:

   ```
   uv run base-harness-prompts record <prompts directory>
   ```

3. A new prompts directory must also be added to the `check` line in `.githooks/pre-commit`. Your
   own project needs its own hook: copy that file, put your folders in it, and run
   `git config core.hooksPath .githooks`.

The hook refuses a commit whose versions are out of date and prints the command to run. It looks at the
files on disk, not at what is staged, so stage both. The
directory must be in a git repository.

Exact API: [`docs/contracts/prompts.md`](../../../docs/contracts/prompts.md).
