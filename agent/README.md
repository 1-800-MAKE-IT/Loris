# Loris, the agent

A lean agent for the terminal: it reads, changes and runs what is in the folder you start it in. It is made for code
first, and does other work with files as well. The design and its reasons are in [the plan](../docs/loris-plan.md).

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

To change model, type `/model`: the same chat goes on with the other one, which does not see the first one's
reasoning. If that model cannot be opened, for example because its key is not set, you stay where you were. `local`
holds less, so a chat above 40,000 tokens has to be shortened with `/compact` before it can go there. The same is true
when you start with `local` and open such a chat from `/chats`. The server for `local` must already be running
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

Type `/` to see the commands. In a menu, the arrow keys move, Enter picks and Esc leaves.

| Command | Also | Does |
|---|---|---|
| `/new` | `/clear` | Starts a new chat. This one is kept |
| `/chats`, `/chats 2` | `/resume` | A menu of this folder's chats: Enter opens one, `r` renames it, `d` deletes it for good. With a number: opens that one |
| `/rename TITLE` | | Gives this chat a title; without one it is your first message |
| `/history`, `/history 3` | | Lists your messages; shows the third and what followed |
| `/branch 3` | `/rewind` | Goes back to your third message, to change it, in a new chat. Files stay as they are |
| `/model`, `/model local` | | Goes on with another model |
| `/mode`, `/mode edits` | `/permissions` | Changes what needs your approval |
| `/compact` | | Shortens the conversation now |
| `/compact auto on`, `off`, `60000` | | Sets when that happens by itself (below) |
| `/status` | `/context`, `/cost` | Title, model, context, cost and mode |
| `/trace` | | Shows every step of the last response again, subagents included |
| `/init` | | Has an `AGENTS.md` written for this folder |
| `/help`, `/exit` | `/quit` | |

**Long conversations** are shortened by themselves at `compact_at_tokens`, if `auto_compact` is on in the settings file.
`/compact auto` changes that for every chat until you leave the program or change the model, and it goes for the worker
too. With it off, a chat that fills the model's context stops with an error until you use `/compact`.

Everything is saved at each step in `~/.loris` (or the folder `LORIS_HOME` names), so a chat
survives a crash or a closed window. One chat can be open in one terminal at a time.

## What you see

```
> Fix add in sums.py
◆  3.1s  3,697 → 63 tokens
◈ worker  Fix add in sums.py
│ ◆ I look first.  2.4s  1,020 → 60 tokens
│ ✎ edit_file  sums.py  +1 -1  ✓ 0.1s
│ $ bash  pytest -q  ✓ 1.0s
│ ⚖ review  ✓ 2.0s
╰ ✓ 8.0s

18.0s · 3 agent turns · 2 tool calls · 1 subagent · $0.0121 · context ███░░░░░░░ 28%
```

- Every step of every agent is a line, printed when it ends, with its time; an agent's turn (`◆`) also has the tokens it
  read and wrote. A subagent's steps are under its own coloured guide.
- What runs now is at the bottom, with a clock, below the text as it is written.
- `✓` done, `✗` failed, `⊘` refused, `?` waits for you.
- The bar shows how full the context is: at 100 % the conversation is shortened. It is under the prompt too.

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
did), how many replies a worker has for one task, whether and when a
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
| 4 | `chats/` | Stored chats: send, stop, repair, go on, branch, rename, delete |
| 5 | `application/` | Settings, prompts, the explorer; puts everything together |
| 6 | `terminal/`, `cli.py` | The screen, the keyboard and the commands |

The rules a change must keep:
- Messages are only ever added, and the system prompt of a chat never changes. The model's cache and its
  reasoning depend on it.
- A chat may be stopped at any moment. `ChatThread.repaired_state` runs before anything is added to it.
- What a model, a file or a command wrote is printed through `printable`.
- After changing a prompt: `uv run python -m base_harness.prompts.versioning_cli record agent/src/loris/prompt_templates`.
