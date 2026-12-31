# The coding harness

A lean coding agent for the terminal: it reads, changes and runs the code in the folder you start it in. The
design and its reasons are in [the plan](../docs/loris-plan.md).

## Commands

```
python -m loris chat                                      # asks which model, then a chat about the current folder
python -m loris chat --provider local                     # the same, without the question
python -m loris run "Fix the failing test" --provider anthropic --mode auto    # one task, one answer
```

`loris` does the same as `python -m loris`; some Windows machines block it.

| Option | Meaning |
|---|---|
| `--provider` | `anthropic`, `bedrock`, `openai`, `deepseek` or `local`, or a provider file of your own. `chat` asks when it is left out; `run` needs it. There is no default: nobody should pay one they did not pick |
| `--settings` | A settings file instead of `configs/settings/<provider>.yaml`. Needed with a provider file of your own |
| `--mode` | What needs your approval (below), instead of `approval_mode` in the settings file |
| `--json` | Only for `run`: the answer with its cost, model calls and chat identifier |

To change model, leave with `/exit` and start again. `/chats` still opens your earlier chats, whichever model they
were with; the new model does not see the old one's reasoning. `local` holds less: `/compact` a chat above about
45,000 tokens (`/status` shows it) before you leave the bigger model. The server for `local` must already be running
(`configs/providers/local.yaml`).

## Approvals

| Mode | Commands | Changes to files | Outside the folder, `.env` files, changes in `.git` |
|---|---|---|---|
| `plan` | refused | refused | reading is asked |
| `ask` | asked | asked | asked |
| `edits` | asked | free | asked |
| `auto` | free | free | free: only for a folder or machine you can lose |

Shift+Tab goes to the next mode, but never to `auto`: that takes `/mode auto` or `--mode auto`. The line under the
prompt shows the mode. A subagent works under the same mode.

In every mode, `auto` too, changes to the operating system, installed programs, whole drives and the folders around
your project are refused. Commands are judged by their text, so this stops accidents, not every case
(`conversation/protected_places.py`).

The agent's own notes in `.loris/notes/` need no approval in any mode; git ignores that folder. You can read them at
any time to see its plan and to-do list.

Answer `y`, `n`, or `n` and a reason that the agent gets. `a` allows this exact command for the rest of the
chat. In `run` nobody can answer, so a call that needs approval is refused and the agent goes on without it.

## In the chat

Enter sends. Alt+Enter adds a line. Ctrl+C stops the work, and Enter alone then goes on from there; twice at an
empty prompt, or Ctrl+D, leaves.

| Command | Does |
|---|---|
| `/new`, `/chats`, `/chats 2` | Starts a chat; lists this folder's chats; opens the second |
| `/history`, `/history 3` | Lists your messages; shows the third and what followed |
| `/branch 3` | Goes back to your third message, to change it, in a new chat. Files stay as they are |
| `/compact` | Shortens the conversation now. It also happens by itself at `compact_at_tokens` |
| `/mode`, `/mode edits` | Lists the approval modes; changes the mode |
| `/status`, `/help`, `/exit` | |

Everything is saved at each step in `~/.loris` (or the folder `LORIS_HOME` names), so a chat
survives a crash or a closed window. One chat can be open in one terminal at a time.

## Subagents

For anything that is not trivial the agent plans first, and hands the work to subagents with a conversation of their own,
so that its own stays small. `explorer` searches and reads. `worker` changes files and runs commands; its questions come
to you like the main agent's, with its name in front, and it waits for your answer. Every subagent's work is checked by one more
model call, which sends clearly insufficient work back once.

## In your project

- `AGENTS.md`, or else `CLAUDE.md`: its first 8,000 characters are part of every new chat.
- `.loris/skills/<name>/SKILL.md`: skills of your own. A line each in the prompt; the agent loads the
  rest when it needs it. `debugging` is included.

## Settings and cost

`configs/settings/<provider>.yaml` names the three models (one works, a cheaper one searches, one checks what subagents
did), how many replies a worker has for one task, when a
conversation is shortened, the approval mode a chat starts in, and the caps of a turn. A turn that reaches a cap stops, and your next message starts
a new one. `web_search: true` adds a web search; it needs `TAVILY_API_KEY`.

Costs come from the prices in the provider file. Bedrock's file has none, so it shows $0. What a failed step
cost counts towards the cap, but is missing from the chat's total.

## Packages

Imports go downwards only; a test enforces it. Each file starts with its contract.

| Layer | Package | Owns |
|---|---|---|
| 1 | `workspace/` | Files and programs, on this machine or elsewhere |
| 2 | `tools/` | `bash`, `read_file`, `edit_file`, `write_file`, `search_files`, `web_search` |
| 3 | `conversation/` | The state and graph of one turn: model, approvals, tools, shortening |
| 4 | `chats/` | Stored chats: send, stop, repair, go on, branch |
| 5 | `application/` | Settings, prompts, the explorer; puts everything together |
| 6 | `terminal/`, `cli.py` | The screen, the keyboard and the commands |

The rules a change must keep:
- Messages are only ever added, and the system prompt of a chat never changes. The model's cache and its
  reasoning depend on it.
- A chat may be stopped at any moment. `ChatThread.repaired_state` runs before anything is added to it.
- What a model, a file or a command wrote is printed through `printable`.
- After changing a prompt: `uv run python -m base_harness.prompts.versioning_cli record agent/src/loris/prompt_templates`.
