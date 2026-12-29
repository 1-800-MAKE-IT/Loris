# Skills

**Job: give an agent instructions it reads only when it needs them.** A long prompt costs tokens on
every call. A skill costs one line until the model decides to open it.

Layer 4. It is built on `tools`, because opening a skill is a tool call.

## How it works

1. Each skill is a folder with a `SKILL.md`: a short header (name, description) and a body.
2. `open_harness` reads all of them at the start, so a broken file fails before any model call.
3. An agent's YAML selects the skills it may use. Their names and descriptions are listed in its
   system prompt.
4. The agent gets one extra tool, `load_skill`. Calling it returns the body, which then stays in the
   conversation for the rest of the task.

A body is text for the model. Nothing in it is executed.

## What is in here

| File | What it holds |
|---|---|
| `skill_catalogue.py` | Reads the folder, checks each header, writes the list for the prompt |
| `load_skill_tool.py` | The `load_skill` tool |

## Skill, prompt or tool?

| Use | For |
|---|---|
| A prompt | What the agent must know on every task |
| A skill | Guidance it needs on some tasks |
| A tool | Something it must do or look up |

## Add a skill

1. Create `<skills directory>/<skill-name>/SKILL.md`. The folder and the `name` must match, in
   lowercase letters, digits and hyphens, starting with a letter, at most 64 characters. The
   description is one line:

   ```
   ---
   name: sql-style
   description: SQLite query style for the sales database.
   ---
   - Name the columns you select; never use SELECT *.
   ```

   The description is all the model sees when it decides, so say when the skill helps.

2. Pass the directory to `open_harness(skills_directory=...)`.
3. Select the skill in an agent's YAML: `skills: [sql-style]`. The agent's system prompt template
   must print `skills_index`, as `react_agent_system.md.j2` does; without it the model is never told
   which skills it has.

An agent that selects a skill that does not exist fails when it is built. A model that asks for one
gets an error it can act on.

Exact API: [`docs/contracts/prompts.md`](../../../docs/contracts/prompts.md), section "skills/".
