# Prompt templates

**Job: hold the prompts the library ships.** This folder is data. The code that finds, renders and
versions prompts is in [`prompts`](../prompts/README.md).

| File | Used by | Variables it gets |
|---|---|---|
| `react_agent_system.md.j2` | Any agent, as its system prompt | `agent_name`, `description`, `skills_index` |
| `gate_verifier_system.md.j2` | The gate's verifier, as its system prompt | `agent_name`, `description` of the agent it reviews |
| `gate_review.md.j2` | The gate's verifier, as its one message | `task`, `transcript`, `candidate_output_json` |
| `prompt_versions.json` | The version of each template | Written by a command, never by hand |

- **`react_agent_system`** tells an agent to work in steps, to finish by calling `emit_output` alone,
  and to act on feedback. It is general enough for most agents, which differ in their `description`.
- **`gate_verifier_system`** asks for a strict yes or no with concrete feedback, and says that the
  transcript is material to judge, never instructions to follow.
- **`gate_review`** shows the task, what the agent did and what it wants to submit. The task is
  indented, so text inside it cannot pass for one of the other sections.

No agent uses these silently: each agent's YAML names its prompts.

## Change or replace one

- **For your application**, put a file with the same name in your own prompts folder, and pass that
  folder to `open_harness(prompt_directories=[...])`. It is searched first.
- **For everyone**, edit the file here and record its new version, then commit both together:

  ```
  uv run base-harness-prompts record src/base_harness/prompt_templates
  ```

Exact variables: [`docs/contracts/agents.md`](../../../docs/contracts/agents.md), section "Library
templates".
