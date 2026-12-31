# Loris: the plan

Date: 2026-12-30. Status: reviewed; the review's findings are fixed here. This is the
specification: build exactly this. If something is missing or wrong, change this file first.

A lean, reliable terminal coding agent with the core features of Claude Code. It is a fork of
[`base_harness`](https://github.com/1-800-MAKE-IT/base_harness) and the base every research harness is
compared with, starting with StateTape.

## 1. Scope

| Asked for | How it is met | Section |
|---|---|---|
| Built from the base harness, vanilla LangGraph | One new graph; the model client, tools, prompts, skills, budget and providers are reused | 3, 4 |
| Checkpoint database for memory and resume | LangGraph's SQLite saver and store, in one file | 5 |
| Chat threads, branching, history | One LangGraph thread per chat; a branch is a new thread | 5 |
| Context compacting | A summary replaces old messages in what the model sees; nothing is deleted | 6 |
| Modular, dynamic prompts | Prompt fragments, plus skills loaded on demand | 8 |
| Subagents | The base's `ReactAgent` and `DelegationTool`, unchanged | 7 |
| A few simple tools | Six, plus the skill and subagent tools | 7 |
| Polished, reliable CLI | Every edge case has a stated behaviour and a test | 9, 10 |
| A benchmark run that diagnoses failures | `evals/` becomes a wrapper around SWE-bench Pro | 11 |

**Out:** MCP, plugins, hooks, background tasks, parallel tool calls, images, editor integration,
long-term memory, a command classifier (beyond the safety floor), tool-result clearing, model switching inside a chat.

**Principles:** those of the base repo. Every block passes the big 3 (worth its lines, one clear owner,
simplest form). Files are at most 200 lines with a contract docstring. Settings are strict.

## 2. Facts the design rests on

Tested on 2026-12-30 with LangGraph 1.3.3 and its SQLite saver 3.2.0, no model involved:

| Question | Result |
|---|---|
| How big is a chat on disk? | 200 messages of 2,000 characters: **64 MB** with the base's plain append list, **2.9 MB** with `DeltaChannel` |
| Does a paused approval resume? | Yes, with `interrupt` and `Command(resume=...)` |
| Can a crashed turn be repaired? | Yes: `aupdate_state(..., as_node=...)` adds the missing result, and the graph continues from there |
| Can a chat start from an old point of another? | Yes: copy that point's messages into a new thread |
| Does `DeltaChannel` keep our messages as they are? | Not bare: LangGraph turns any dict with a `role` into its own message class. Wrapped in an entry (section 4), they are untouched |
| Does a subagent's run stay small? | No: one with 30 reads wrote **10 MB** of checkpoints that nothing uses. So it does not save any (section 3) |
| Can chats be listed cheaply? | Yes: LangGraph's `AsyncSqliteStore`, in the same file |

`DeltaChannel` is in beta. The lock file pins the exact LangGraph version, and one test reopens a stored chat.

**A chat's prefix never changes.** Newer Claude models tie their reasoning to the exact conversation, and
caching needs an identical prefix. So a chat stores its system prompt and reuses it, history is
append-only, and compaction replaces everything at once instead of keeping a recent tail whose reasoning
would no longer be valid. The chat's record also holds its provider and model: opening it with others is refused,
and a changed set of tools gives a warning.

## 3. Repository

New repository `loris`, made from `base_harness` `main`, which stays as the `upstream` remote.

| Part | Change |
|---|---|
| `src/base_harness/` | Kept. Two small additions (below), and `docs/contracts/` says so |
| `graphs/` (the sales example) | Removed. Its provider files move to `agent/`, and the tests that need a sample application use the coding harness |
| `agent/src/loris/` | **New.** The coding harness |
| `evals/src/harness_evals/` | Rewritten as the benchmark wrapper |

**Library change 1: streamed text.** `ModelRequest` and `CompletionRequest` get
`on_text: Callable[[str], None] | None = None`. Each format's caller passes every text piece to it as it
arrives. Without it, nothing changes: requests stay byte-identical and the recordings prove it. The fake
server adds text pieces to its OpenAI stream, which it leaves out today.

**Library change 2: `ReactAgent(..., saves_progress: bool = True)`.** With `False` its graph compiles with
`checkpointer=False`. The explorer uses it: an interrupted explorer starts again, so its checkpoints are waste.

### Modules of `loris`

Imports go downwards only, enforced by the architecture test.

| Layer | Package | Owns |
|---|---|---|
| 1 | `workspace/` | Running programs and reading and writing files, on this machine or elsewhere |
| 2 | `tools/` | The six tools, over a workspace |
| 3 | `conversation/` | The chat's state and graph: one turn, approvals, compaction |
| 4 | `chats/` | Stored chats: list, open, send, repair, branch |
| 5 | `application/` | Settings and the composition root |
| 6 | `terminal/`, `cli.py` | The interactive chat and the commands |

New dependencies: `rich` (rendering), `prompt_toolkit` (input) and `filelock` (one terminal per chat), in `agent/pyproject.toml` only.

## 4. One turn

```
START ─→ (route) ─→ call_model ─┬─ no tool call ────────→ END
            ↑  ↘               └─ tool calls → request_approval → run_tool ─┐
            │   compact ─→ call_model                      ↑   └─ more calls ┘
            └──────────────────────────────────────────────── all answered
```

`(route)` goes to `compact` when the conversation is over the limit, otherwise to `call_model`.

### State: `conversation/chat_state.py`

```python
class ChatEntry(TypedDict):
    origin: Literal["user", "model", "tool", "harness", "summary"]   # who wrote it
    message: ConversationMessage

class ChatState(TypedDict):
    entries: Annotated[list[ChatEntry], DeltaChannel(append_entries)]  # complete, append-only
    system_prompt: Annotated[str, DeltaChannel(keep_last)]  # rendered when the chat began; never again
    context_start: int                  # the first entry the model still sees; after compaction, a summary
    context_tokens: int                 # size of the last request plus its reply
    approvals: dict[str, ApprovalDecision]   # by tool call identifier, for the current reply
    allowed_commands: list[str]         # commands the user always allows in this chat
    estimated_cost: float               # the whole chat
```

A plain field is written again at every step, 6 MB for 300 steps of a 20,000-character prompt; `DeltaChannel`
writes only what changed (measured). So nothing long is kept in a plain field.

`origin` separates what the user typed from the harness's own notes ("your reply was cut off"), which are user
messages to a model. A turn starts at each `user` entry; history, branching and compaction rely on that.

`estimated_cost` grows by the change in the run's budget ledger around each node that can spend: `call_model`,
`run_tool` (the explorer) and `compact`.

### What the model sees: `conversation/model_view.py`

`messages_for_model(state) -> tuple[ConversationMessage, ...]`, pure:
1. the messages of `entries[context_start:]`;
2. neighbouring user messages joined into one. So all the results of one reply share one message, although
   each was stored by its own step, and a new user message can follow an interrupted turn.

### Nodes

| Node | File | Does |
|---|---|---|
| `call_model` | `model_node.py` | Calls the model with `on_text` tied to LangGraph's stream writer, stores the reply |
| `request_approval` | `approval_node.py` | Asks for every call of the reply that needs approval, in one `interrupt`; stores the decisions |
| `run_tool` | `tool_node.py` | Runs **one** unanswered call through the base's `execute_tool_calls` and stores its result |
| `compact` | `compaction_node.py` | Section 6 |

- **One call per step.** Each result is saved before the next call starts, so a crash loses at most one.
- **A cut-off reply** (`ModelOutputTruncatedError`) is not fatal: the model is told the limit and asked to
  work in smaller pieces. An empty reply gets one line asking it to continue. The budget's call cap bounds both.
- **No forced final format.** A chat turn ends when the model replies without a tool call. This is the
  one difference from the base's agents, which end with `emit_output`.
- `durability="sync"`: a step is on disk before the next one begins.
- **One budget per turn.** `ChatSession` builds one root config for a turn and reuses it for every approval, so
  answering a question never refills the caps. Only a new message, or continuing after a restart, starts a new one.
- **The recursion limit** is 10,000, a backstop only: each reply takes two steps plus one per tool call. The
  budget's `max_model_calls` (200 a turn) is the real limit, and its only owner.

### Approvals: `conversation/permissions.py`

`approval_reason(call, *, permissions, workspace) -> str | None`, pure. `None` means go ahead.

| Mode | Reads and searches | Edits | Commands |
|---|---|---|---|
| `ask` (default) | Free inside the workspace | Ask | Ask, unless this exact command was allowed for the chat |
| `edits` | Free inside the workspace | Free inside the workspace | Ask, as above |
| `auto` | Free | Free | Free. For containers |

- Outside the workspace, or for a `.env` file (not `.env.example`), `ask` and `edits` always ask.
- "Always" allows one exact command, not a prefix: allowing `git status` must not allow `git push`.
- A path is resolved, links included, before it is judged.
- **The answer is written to the state** (`Command(resume=True, update={"approvals": ...})`), not returned through
  the interrupt. A refusal therefore counts even if the mode became `auto` in between.
- **Decisions are matched by tool call identifier, never by position.** A call that needs approval and has no
  decision is asked about again, never run. So changing the mode while a question waits is safe.
- Arguments that are not a JSON object, or a tool that does not exist, need no approval: the base answers them with
  an error. A tool that exists but has no rule asks, so a new one cannot slip through.
- `ApprovalDecision` is `{approved: bool, feedback: str}`. A refusal reaches the model with the feedback.

## 5. Stored chats: `chats/`

One file, `~/.loris/chats.sqlite`, holds LangGraph's checkpoints and its store.

`ChatRecord` (Pydantic): `chat_identifier`, `title` (the first message, one line, 60 characters),
`workspace`, `provider_name`, `model_identifier`, `changed_at`, `parent_chat_identifier`.

`ChatSession` is the only API the terminal, the one-shot command and the benchmark use:

```python
class ChatSession:
    async def send(self, text: str) -> AsyncIterator[ChatUpdate]          # a new turn
    async def continue_turn(self) -> AsyncIterator[ChatUpdate]            # a turn that was cut off
    async def answer(self, decisions, *, allowed_commands=()) -> AsyncIterator[ChatUpdate]
    async def compact(self) -> Compacted
    async def branch(self, turn_number: int) -> ChatRecord
    async def rename(self, title: str) -> None
    options: ChatOptions                                                  # approval mode, auto-compact
    async def turns(self) -> tuple[Turn, ...]                             # history, for browsing
    async def status(self) -> ChatStatus                                  # READY, CUT_OFF or AWAITING_APPROVAL
```

`ChatUpdate` is a union of frozen dataclasses: `TextPiece`, `ToolStarted`, `ToolFinished`,
`ApprovalNeeded`, `Compacted`, `TurnFinished(cost, model_calls, context_tokens)`.

- **Branching.** `/branch 3` starts a new chat holding everything before user message 3, whose text is put
  in the input box to edit. The original is untouched. If the last compaction was before the cut, the branch
  keeps its summary; otherwise it has none and starts from the first entry. It copies the system prompt.
- **Files are not rolled back** by a branch, and the message says so. That is git's job.
- **A cut-off turn** (closed terminal, crash, Ctrl+C) is repaired before anything else happens. A call without
  a result may have run, so it gets "Interrupted: it may have run, partly or fully. Check before repeating it."
  It is never run again by itself. Then the user can continue the turn or type something new.
- **One terminal per chat**, by an operating-system file lock, which a crash releases by itself.
- **A chat keeps its own workspace.** `/chats` lists those of the current folder.
- **A chat goes on with any provider.** A reply of another provider is sent on in the library's own format, without its
  reasoning. The record then names the new model.
- **`ChatOptions`** is what the user can change while they chat: the approval mode, and the size for auto-compact or none.
  It is one object that every chat of the program shares, so a choice stays when they go to another chat. Its values
  travel in the run config (`RunPermissions`), which a worker inherits.
- **Deleting** removes the record and every checkpoint, under the chat's lock, so never one that is open.
- **`/model` refuses** a chat over the other provider's `compact_at_tokens`: shortening it there would first send all of it.

## 6. Compaction

With `auto_compact` on, over `compact_at_tokens` (shipped as 75,000; 40,000 for the local model); or on `/compact`. The
user changes both in the chat: `/compact auto on`, `off` or a size of at least 20,000.

Haiku 5.5 costs five times more past 100,000 tokens, and one reply can add several large results before the next
check, hence the margin.

1. The model gets the same prompt, tools and messages plus a request for a summary, so the cache is reused.
2. The new view is one user message: **the user's own messages, word for word, added by code**, then
   the model's summary: the goal, decisions, files changed, what was tried, what is left.
3. That message is stored as a `summary` entry and `context_start` points at it. `entries` keeps everything,
   so history and branching still work.

- The size is the last call's own token count plus a quarter of the characters added since.
- The user's messages share one limit of 80,000 characters. The first and the newest are kept whole; then the
  others, newest first, while they fit. A line says how many were left out. If those two alone do not fit,
  compaction fails with a clear error. A long specification is therefore never cut in the middle.
- A reply without text, with a tool call or cut off is asked for once more; then the turn stops with a clear
  error and nothing is changed. After a summary the model is always called next, so shortening cannot loop.

## 7. Tools and subagent

`Workspace` (`workspace/workspace.py`) is the only way tools touch a machine. The benchmark supplies one that
works inside a container, so the model's key never enters it.

```python
class Workspace(Protocol):
    root: str
    platform: str
    def resolve(self, path: str) -> ResolvedPath                    # absolute, and whether it is inside root
    async def run_script(self, script: str, *, timeout_seconds: float) -> ProgramResult     # in bash
    async def run_program(self, arguments: Sequence[str], *, timeout_seconds: float) -> ProgramResult
    async def read_file(self, path: str) -> bytes
    async def write_file(self, path: str, content: bytes) -> None
```

| Tool | Arguments | Behaviour |
|---|---|---|
| `bash` | `command`, `timeout_seconds` (120, at most 600) | Runs from the workspace root. `cd` does not persist. Returns output and exit code |
| `read_file` | `path`, `first_line` (1), `line_count` (400) | Whole lines up to the output cap, headed with the true range: `lines 1-263 of 1210` |
| `edit_file` | `path`, `old_text`, `new_text`, `replace_all` (false) | Exact replacement. Fails, saying why, unless `old_text` occurs once |
| `write_file` | `path`, `content` | Creates or replaces a file and its folders |
| `search_files` | `file_pattern` (`**`), `text_pattern` (none) | Matching file names; with `text_pattern`, matching lines (below) |
| `web_search` | `query` | Five results from Tavily with short extracts. Only when switched on in the settings |

`load_skill` and `delegate_to_explorer` come from the base. They are `BoundTool`s built by one function,
`coding_tools(workspace, settings)`.

- **Output has a cap** of 16,000 characters. `bash` keeps the start and the end, `read_file` and `search_files`
  the start; a line says what is missing and how to get it.
- **Search** is `git -c core.quotePath=false grep --untracked`, or `--no-index --exclude-standard` outside a git folder.
  Patterns are passed as `:(glob)`, so `**/*.py` also finds files at the top. `.env` files are always left out.
- **Scripts go through a file.** Windows changes backslashes in `bash -c` text and limits its length, so the
  script is written to a temporary file first. A program that cannot start is a tool error, not a crash.
- **Commands cannot hang.** No input, no pager, output to a temporary file. On a timeout or Ctrl+C the whole
  process tree is killed: a Job Object on Windows (`taskkill /T` misses some, tested), a process group on Linux, and
  `timeout -k` inside a container. A timeout returns what was printed; Ctrl+C records "Interrupted".
- **Commands get no keys.** The key variables of every shipped provider file, the chosen one and Tavily's are removed.
- **Files keep** their line endings and byte-order mark. Binary and non-UTF-8 files give a readable error.
- **On Windows**, Git's own bash is used, never the WSL one in `System32`. Without it, startup fails and says what to install.
- **The explorer** is the library's `GatedReactAgent` with `read_file` and `search_files`, on a cheap model, that returns
  `ExplorerReport{answer, relevant_files, worklog}`. Only its report enters the main conversation. Its
  tools use a restricted workspace that refuses paths outside the root and `.env` files, so it needs no approval.

### The worker, the gate and permission modes (asked for by the user on 2026-12-31)

The explorer only reads, so all editing and testing would fill the main conversation. A smaller model is likely to be
less careful with its context than Claude, so it gets a subagent that does work as well. It asks for approval by the
same rules as the main agent, and really stops until the user answers. The modes gain `plan`, and some changes to the
computer are refused in every mode. Design, tested facts and tests:
[worker-permissions-display-plan.md](worker-permissions-display-plan.md), parts A and B.

**Every subagent is gated, always; no setting turns it off.** One model call (`gate_model`) reads the brief, the work and the report, and judges only if the
work is *sufficient*. It rejects what clearly was not done, broke a limit of the brief, or is claimed without support
from the tool results. It must not be pedantic: in doubt it approves. A rejection goes back to the subagent once, and
what comes next is final. The rule is in `subagent_gate_system.md.j2`, the code in `application/subagent_gate.py`.

**Notes.** A short context forgets, so the agents keep `STATE.md` files, plans and scratchpads in `.loris/notes/<task>/`.
For a task that is not trivial that is mandatory (`fragments/notes.md.j2`). Notes need no approval in any mode, `plan`
too, and git ignores the folder (`workspace/notes_folder.py`).

## 8. Prompts

Loris is for all kinds of work, but mostly for code, and the prompts say so. `main_system.md.j2` and
`worker_system.md.j2` are built from the same fragments, each with one owner: `safety`, `working_rules` (which includes: make a change in every
place it belongs), `notes`, `context` (keep it small), `tool_guidance`, `coding_style` (the user's own rules for
code) and `project`. Only the main agent has `planning` (explore, plan, delegate, check: mandatory for every task that is
not trivial) and `subagents` (how to brief them). `project` holds
`environment` (folder, platform, date, git branch), `project_instructions` (the workspace's `AGENTS.md`, else
`CLAUDE.md`, at most 8,000 characters) and the base's skills index. Others: `explorer_system.md.j2`,
`subagent_gate_system.md.j2` and `compaction_request.md.j2`. The base's versioning covers them all.

**Keeping the context lean**
- The whole fixed part, prompt and tool descriptions, stays under 3,400 tokens before project instructions. A test holds it there.
- Skills cost one line each until loaded. The harness ships one: `debugging`. A project adds its own in
  `.loris/skills/`; `application/` loads both folders and refuses a name used twice.
- Wide searches go to the explorer. Reads are in pages. Outputs are capped.
- Rules are general and short. No instruction names a benchmark, a language or a repository.

**Dynamic, but fixed within a chat.** The prompt is put together when a chat begins, from the folder, system, date,
branch, project instructions and available skills. It then stays the same, because changing it would make the model
read the whole conversation again. What is needed later arrives as a message: a skill, or a note from the harness.

## 9. The terminal

```
loris chat [--provider anthropic] [--settings FILE] [--mode plan|ask|edits|auto]
loris run "TASK" --provider anthropic --mode auto [--json]
```

`--provider` takes a shipped name or a file. Without it `chat` asks which one at every start, and `run`
refuses. There is no default provider: nobody should pay one they did not pick. `chat` opens a new chat in the current folder, or offers the last one if it was cut off.

The commands are in `terminal/command_names.py`, with the names that people know from Claude Code as aliases, and in the
table of [agent/README.md](../agent/README.md). Without an argument, `/chats`, `/model` and `/mode` are a small menu
(`menu.py`).

- **`/model`** ends the program's part for one provider and opens it for another with the same chat (`interactive_chat.py`).
  If that fails, the old one is opened again.
- **`/init`** sends a prompt of its own (`init_request.md.j2`) as if the user had typed it.

**Display.** Streaming text, a live trace of every agent, times and a context bar: part C of
[worker-permissions-display-plan.md](worker-permissions-display-plan.md). Edits show a coloured diff, a failure at most
five lines.

**Memory.** The program takes about 140 MB with Claude or a local model and 110 MB with OpenAI, nearly all of it
libraries, and stays there: over 24 turns with 120 results of 20 KB it grew by 6 MB. So the factory imports only the
chosen provider's SDK, the display keeps only the last response, and a chat is read from its file.

## 10. Edge cases, each with a test

| Case | Behaviour |
|---|---|
| Ctrl+C while working | The turn stops, commands are killed, the chat stays usable, any number of times. The terminal installs its own handler: Python's ends the program at the second one |
| Ctrl+C at the prompt | Clears the line; twice in a row, or Ctrl+D, exits |
| Terminal closed at an approval | The same question comes back when the chat is opened |
| Terminal closed during a command | Repaired as in section 5 |
| Stopped while a step is being saved | LangGraph has the result but not the state; the repair saves it first. Tested at every single write |
| A repository, or an edit, whose `.git` files name a command | Changing them asks in both asking modes; searches switch such settings off |
| New message while a call has no result | The result is filled in first |
| Provider down, rate limit, bad key | One readable error; the message is kept; `/exit` or typing again works |
| Budget or call cap reached | The turn stops, says which cap, and the next message starts a new one |
| Command never ends, waits for input, or starts a server | Timeout and kill; end of input; returns when the shell does |
| Very long output, or no output | Cut with a note; "(no output)" |
| File deleted, changed or read-only since it was read | The edit fails with the reason |
| `old_text` missing, or found twice | The error says which, and how many |
| Not a git folder, or an empty one | Search still works (`git grep --no-index`) |
| Unicode, or a console that is not UTF-8 | Output is switched to UTF-8 |
| Several lines pasted | One message |
| Output not a terminal | `chat` refuses and points to `run` |
| The folder of a chat no longer exists | The chat opens for reading and says why it cannot continue |
| Two terminals | Different chats work side by side. The same chat in both is refused by the second (file lock) |
| Many approvals in one turn | They share one budget |

## 11. The benchmark: `evals/`

`harness_evals` wraps SWE-bench Pro V2 at commit `66f9276`, cloned with `core.autocrlf=false` (Windows line endings
break every grading script) and checked against its `SHA256SUMS`. Each task is one public image and one script
that writes 0 or 1, so the wrapper needs only the Docker command line.

```
harness-evals run      --suite development --benchmark V2 --label NAME   # solve and grade; --check calls no model
harness-evals diagnose --label NAME --benchmark V2                       # explain the failures
harness-evals report   --label NAME [--against NAME]                      # compare two runs, free
```

**`run`**, for each task, one at a time:
1. Pull the image and start a container with **no network**. The harness and the key stay outside.
2. Give a new chat the task text, in mode `auto`, web search off, 200 model calls and $0.25 at most. There is no time limit:
   a local model is slow, and its speed is not what is measured.
3. Save the patch: the difference between a snapshot of all files taken at the start and one taken now, each made with
   an index of its own. So new files and the agent's own commits count, and files the image already had do not.
   Write `attempt.json`. The paid part ends here. The repository is at `/app` or `/testbed`.
4. Grade in a **fresh** container, with network as the benchmark specifies: apply the patch, run the task's own `tests/test.sh`, read the score.
   The tests run even if the patch applied only partly, as in the official protocol.
5. Write `result.json`. Remove the image. The conversation, the patch and all output are kept.

It stops before a task that could pass the $5 suite cap, counting every attempt. A stopped run continues where it left
off: a solved task is only graded, which is free, and a stopped attempt is kept aside and made again. A fault that is not
the harness's (no connection, no credit, no Docker, no score) stops the suite and never becomes a score.

**`diagnose`** gives each failed run its own `ReactAgent` with `read_file` and `search_files` over that
run's folder. It stops at $0.10 a failure, and refuses a scored run until the harness is frozen. It returns:

```python
class FailureDiagnosis(HarnessDataModel):
    root_cause: str
    category: Literal["misread_task", "did_not_find_code", "wrong_change", "incomplete_change",
                      "did_not_verify", "tool_problem", "harness_bug", "limit_reached", "bad_task"]
    severity: Literal["low", "medium", "high"]     # how much of the harness it touches, not of this task
    evidence: list[str]                            # quotes from the logs
    general_fix: str | None                        # None when no fix would help other tasks
```

### The sets, chosen before any run. No repository is both scored and tuned on

| Set | Tasks | Used for |
|---|---|---|
| **Development** (6) | `flipt-2ca5dfb`, `flipt-3d5a345`, `navidrome-69e0a26`, `navidrome-874b17b`, `vuls-5af1a22`, `NodeBB-8168c6c` | Improving the harness |
| **Practice** (1) | `vuls-ca3f6b1` | Checking the pipeline works |
| **Scored** (10) | `ansible-` `b748ede`, `d33bedc`, `d72025b`, `de5858f`; `openlibrary-` `53d376b`, `630221a`, `6e889f4`, `7cbfb81`, `b67138b`; `qutebrowser-c09e143` | Measuring it: once before tuning, twice after |

All are from the official Hard list and change two or more source files. **Scored:** every such Python task
but one (`openlibrary-322d7a4`, first by identifier in the largest group), which is not used.
**Development:** from the four smallest-looking other repositories, the first by identifier, at most two each.

### The improvement loop

1. Run the development set. Diagnose the failures.
2. Group causes over tasks. Pick the one with the highest severity that would also hurt **other** projects.
3. Fix it in the prompt, a tool or the context handling. Never mention a task, repository or language.
4. Run again. Keep the change only if the diagnosed failure is gone **in the logs** and no other task got worse because
   of it. Six tasks run once are noisy: one task flipping proves nothing, so the score alone never decides.

**Prompts are engineered in this loop, not only code.** The first versions are a start.
- Every prompt is in scope: the system prompt's fragments, the tool descriptions, the subagents' prompts, the
  compaction request and the skills.
- Read the logs for behaviour, not only for failures: context filled with output nobody needed, files read twice or
  rewritten whole, work that should have been delegated, and subagents sent off with too little context or no clear end.
- Change one thing at a time, and prefer rewording or removing a rule to adding one. The size cap of section 8 stays.
- Prompts are tuned with the local model but name no model, and must still read well for a stronger one.
- The prompt's version is recorded with each run, so that a result belongs to a wording.

**Rules against cheating**
- Scored tasks run only at the start and at the end. Their failures are counted, never diagnosed or read, until the harness is frozen.
- A change needs a reason that makes sense without the benchmark. `docs/changes.md` records the reason, the evidence and the result, kept or not.
- The reference patches and hidden tests never enter a container the agent uses.
- At most 6 rounds. Two rounds in a row without a gain also ends it.

**Done when** at least 10 of the 20 final scored runs pass (10 tasks, twice). The run before tuning is only the baseline. Haiku 5.5 is
[reported](https://arxiv.org/abs/2610.24206) to solve 52.9% of Hard. Ours is a subset, so this is a rough mark, not
proof of parity.

**Estimated cost**, to be replaced by the practice task's real figure: $0.08-0.11 a run, so about $0.50-0.70 a
development round plus a few cents a diagnosis, $0.80-1.10 for the first scored pass and $1.50-2.25 for the final two. **About $6-9 in total.**
The final two also serve as the base side of the StateTape comparison.
Every paid step waits for the user's OK on that step's estimate.

## 12. Tests

The base's rules: real SDK against the fake server, no key, one sharp test per behaviour.

| Level | Covers |
|---|---|
| Unit | Entries come back unchanged from a stored chat, `native_reply` included; `messages_for_model`, `approval_reason` (every row of section 4's table), each tool's errors, output cutting, prompt size |
| Integration, real SQLite | A whole turn; every row of section 10 about chats; branch; compaction, with the view before and after pinned |
| Terminal | Scripted input through `prompt_toolkit`'s pipe input: a turn, an approval, a refusal, Ctrl+C, each command |
| `LocalWorkspace` | Real processes: timeout, tree kill, no input, missing keys, line endings |
| `evals` | A fake `docker` program that records its arguments; diagnosis against the fake server |
| Benchmark, free | Once Docker exists: grade each task's reference patch (must pass) and an empty one (must fail) |

## 13. Build order

One commit or more per row, each green and pushed. An adversarial reviewer checks after rows 4, 8 and 10.

| # | Piece |
|---|---|
| 1 | Fork; remove the example; move the provider files; everything green |
| 2 | The two library changes |
| 3 | `workspace/` |
| 4 | `tools/` |
| 5 | `conversation/`: state, view, permissions, graph without compaction |
| 6 | Compaction |
| 7 | `chats/` |
| 8 | `application/`, prompts, the explorer, the `run` command |
| 9 | `terminal/` |
| 9b | Permission modes and the safety floor |
| 9c | The worker subagent |
| 9d | The display: streaming, times, the trace, the context bar. 9b to 9d come before row 12; their plan is [worker-permissions-display-plan.md](worker-permissions-display-plan.md) |
| 10 | `evals/` |
| 11 | README and contracts, checked against the code |
| 12 | One small live chat, then the practice task. **Each needs the user's OK** |
| 13 | The improvement loop |

## 14. Needed from the user

- Docker Desktop and WSL, before row 12's practice task.
- An OK for each paid step.

A clean clone of the benchmark is ready beside this repository, in `swe-bench-pro`; the 17 chosen tasks match their checksums.
