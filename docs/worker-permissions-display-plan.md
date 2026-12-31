# Plan: the worker subagent, permission modes and the live trace

Date: 2026-12-31. Status: built. It extends [the main plan](loris-plan.md) and is build rows
9b to 9d there. Build exactly this. If something is missing or wrong, change this file first.

Order: **A. permissions**, **B. worker**, **C. display**. The worker relies on the permissions, and the display shows
the worker.

## 1. What the user asked for

| Requirement | Part |
|---|---|
| Subagents that do work, so that a smaller model's context stays clean | B |
| Subagents get plenty of context and one narrow, achievable task, and return a short worklog | B |
| A worker that stops for approval really stops | B |
| Simple permission modes to choose from, like Claude Code's | A |
| Hard safety limits: never delete what the computer needs | A |
| Text that streams as it is written; the time each response took | C |
| A trace of the agent's steps, drawn in the chat window, with **more detail than Claude Code shows** | C |
| Animated subagents, each kind with its own colour, so that its trace can be followed | C |
| Icons for agent turns and tool calls | C |

## 2. Facts, tested on 2026-12-31

With the real chat graph, SQLite file, tools and processes. Only the model was scripted.

| Question | Result |
|---|---|
| Does a worker inside a tool step stop at an approval? | Yes. Nothing ran while it waited |
| And after the program is closed there? | The question was still there. After "yes" the command ran once |
| Is anything repeated when it goes on? | No: 6 model calls for 6 replies, over two approvals and three starts of the program |
| Does "no" hold if the mode becomes `auto` meanwhile? | Yes, the refused command did not run |
| What if the user sends a new message instead? | The waiting command never ran. **But the main agent was told that the worker "did not run", although it had already written a file.** B4 fixes this |
| Does LangGraph's stream show every subagent's steps? | The worker's, yes. The explorer's, no: its graph is separate. The library's events cover both |

What made it work: the worker is the chat graph itself, compiled without a saver so that it uses its parent's, and the
user's decisions travel in the run config, which a nested graph inherits. Today they are written to the state of the
outer graph only, where a worker cannot see them.

## 3. Part A: permissions

### A1. The modes

| Mode | Reads, searches | Changes to files | Commands | Like Claude Code's |
|---|---|---|---|---|
| `plan` (new) | free | refused | refused | plan |
| `ask` | free | asked | asked | default |
| `edits` | free | free in the workspace | asked | accept edits |
| `auto` | free | free | free | bypass permissions |

- Chosen by a new key `approval_mode` in the settings file (required, shipped as `ask`), by `--mode` for one start, by
  `/mode`, and by **Shift+Tab** at the prompt, which goes to the next one. Shift+Tab never reaches `auto`: that needs
  `/mode auto` or `--mode auto`.
- The mode is always visible in the line under the prompt. `auto` is red.
- In `plan` a refused call tells the model to describe the change instead. The mode is not in the system prompt, which
  never changes within a chat.
- A mode covers every agent. A subagent never has more rights than the main one. So `plan` need not refuse a worker:
  its own calls are refused, and one that was waiting when the mode changed can still report what it did.
- An answer belongs to one question (`question_identifier`: the step that asked, and the call). A server may give a
  later call the same identifier, and that call is asked about again.
- The safety floor judges what a command acts on, not the words in it. `shell_commands.py` reads the script
  (with `shell_words.py` and `folder_track.py`), `command_targets.py` and `system_commands.py` say what each program
  changes, and `protected_places.py` decides.

### A2. The safety floor: rules in code, in every mode

A prompt asks a model to behave; it cannot make it. The prompt has the rules (`fragments/safety.md.j2`, built). These
come on top, on the user's own machine only and not in the benchmark's containers:

- `write_file` and `edit_file` in a protected place are refused, `auto` included. Protected: the Windows, Program Files
  and ProgramData folders, `/etc`, `/usr`, `/boot`, `/bin`, `/sbin`, `/lib`, `/System`, and the top of any drive.
- A command that deletes, moves, formats or changes rights **and** names a protected place, a whole drive or the home
  folder itself is refused, `auto` included. So are `format`, `diskpart`, `mkfs`, `bcdedit` and `reg delete`.
- Known gap: a command can hide what it does, in a variable or a script. So this stops accidents, not every case.
  `ask` and `edits`, where the user sees each command, are the real protection, and a container is for `auto`.

### A3. Files

| File | Change |
|---|---|
| `conversation/run_permissions.py` (new) | `ApprovalMode` with `"plan"`; `RunPermissions(mode, allowed_commands, decisions)`, carried in the run config (B2) |
| `conversation/permissions.py` | `refusal_reason(call, *, mode, workspace)`: what never runs. `approval_reason` stays as it was: what is asked about |
| `conversation/protected_places.py` (new) | `change_refusal(path)` and `command_refusal(command, *, workspace)`: the safety floor, judged by the text alone |
| `workspace/workspace.py` | `is_disposable: bool`: false for `LocalWorkspace`, true for a container, which has no floor |
| `conversation/tool_node.py` | Asks `refusal_reason` again just before running, so that nothing refused can run by another way in |
| `application/loris_settings.py`, `configs/settings/*.yaml` | `approval_mode` |
| `terminal/mode_line.py` (new), `terminal/user_input.py`, `terminal/slash_commands.py`, `cli.py` | Shift+Tab, the mode line, `/mode plan` |

### A4. Tests

Every cell of the mode table. The safety floor as a table of commands, refused and allowed, with ordinary ones such as
`rm build.log` allowed; both kinds of slash, upper and lower case, `~`, `%SystemRoot%` and `..`. Shift+Tab goes round
without `auto`. No test runs a dangerous command: the rules only read its text.

## 4. Part B: the worker

### B1. What it is

`delegate_to_worker` runs the **same chat graph** as the main agent, with its own state, prompt and tools. So approvals,
interruption, saving, cut-off replies and shortening work the same way, and no second agent loop is written.

- **Task**, three required fields instead of one text, so that a poor brief is refused before it costs anything:
  `task` (one narrow result), `context` (why it matters, what is known, paths and names) and `done_when` (the end, and
  what to report).
- **Tools:** `bash`, `read_file`, `edit_file`, `write_file`, `search_files`, `load_skill`. No subagents of its own.
- **Report:** its last message, capped at 4,000 characters. Its prompt asks for the result, the files it changed, how it
  checked them, what is left, and a worklog of one or two lines.
- **Gate:** its finished work is reviewed once, in a `review` step of its graph (`conversation/review_node.py`). The explorer has the
  same gate through the library's `GatedReactAgent`.
- **Limits:** a new setting `worker_max_replies` (40), inside the turn's budget, which it shares. At its limit the
  main agent is told so, with the files changed so far.
- **One at a time**, as calls already run one by one. Two agents never change files together.
- **Model:** the main one. On a local server that means a second conversation in the same single slot. **Measure:** going
  back to the main conversation afterwards may make the server read it all again (about 250-330 tokens a second in the
  first run, so 40,000 tokens are 2 minutes). If so, try a second slot or saved checkpoints before anything else.

### B2. Approvals

- The user's decisions move from the outer state to the run config: `RunPermissions.decisions`,
  beside the mode. `request_approval` copies them into the state of its own graph.
- One rule for every agent. Starting a worker needs no approval by itself; each of its commands and changes does.
- The question names who asks: `worker wants to run a command`, in the worker's colour, with its task on the line above.
- "Always this command" holds for the chat: the allowed commands also travel in the config.

### B3. Files

| File | Change |
|---|---|
| `conversation/approval_node.py`, `chats/chat_session.py` | Decisions through the config |
| `conversation/chat_graph.py` | `checkpointer` may be `None`: it then saves with its parent |
| `application/worker.py` (new) | `WorkerTool(dependencies, *, reviewer, maximum_replies, system_prompt)`: starts the graph and returns the report |
| `application/subagent_brief.py` (new) | `SubagentBrief{task, context, done_when}`, for the explorer too |
| `application/subagent_gate.py`, `conversation/review_node.py` (new) | The gate |
| `application/agents.py` (new) | Puts the main agent and its two subagents together |
| `prompt_templates/worker_system.md.j2` (new) | The main prompt's safety, style, tools and context fragments, and its own reporting rules |
| `prompt_templates/fragments/subagents.md.j2`, `planning.md.j2`, `notes.md.j2` | When to use which subagent; the mandatory steps; notes |
| `chats/chat_history.py` | B4 |

### B4. Stopping it

- Ctrl+C stops the worker and its command, as for the main agent.
- A worker that was stopped, or whose question was dropped, gets the result: "The worker was stopped. It may have changed
  files: check before you go on", never "did not run". The rule in `results_for_interrupted_calls`: a call that had
  started may have run, also while it waited.

### B5. Tests

The checks of section 2 become tests, over a real SQLite file: stops and stays stopped; closed and opened again; "no"
after a change of mode; two approvals in a row; a dropped question; Ctrl+C in its command. Also: a missing `context` is
sent back without a model call; the main agent's messages hold the report and nothing else of the worker; it is not
offered the subagent tools; its limit.

## 5. Part C: the display

### C1. What it looks like

Changed while building: the first design drew the whole tree again and again. A step is now **printed once, when it
ends**, and only what still changes is drawn live. So the picture cannot outgrow the window, nothing flickers, and the
terminal's own scrolling keeps the whole trace.

```
> Fix the failing test
◆  3.1s  2,140 → 96 tokens                                     printed for good
⌕ search_files  "def add"  ✓ 0.1s
◈ worker  Fix add in sums.py                                   (magenta, its steps under its guide)
│ ◆ I look first.  2.4s  1,020 → 60 tokens
│ ✎ edit_file  sums.py  +1 -1  ✓ 0.1s
◈ worker  Fix add in sums.py  ⠹ 14.2s                          the live region: what runs now
│ $ bash  pytest -q  ⠹ 3.0s
14.2s · 3 agent turns · 3 tool calls · 1 subagent · context ███░░░░░░░ 28%
```

At the end the subagent's branch is closed with its outcome (`╰ ✓ 8.0s`), and the summary line is printed with the cost.

| Who or what | Colour | Icon |
|---|---|---|
| Main agent, worker, explorer | cyan, magenta, blue | `◆` for a turn, `◈` and `◇` for the subagents |
| A tool | the colour of its agent | one each, such as `$` for `bash` and `✎` for `edit_file` |
| The check of a subagent's work | its colour | `⚖` |
| Done, failed, refused, waits for you | green, red, yellow, yellow | `✓` `✗` `⊘` `?` |

- **Colour says who, icon says what, mark says how it went.** Never colour alone. All of it is in `look.py`, with a plain
  set for a terminal that is not UTF-8.
- **More than Claude Code:** the subagents' own steps, and for every agent turn its time and tokens in and out.
- **Streaming:** the reply's unfinished block is drawn live, and printed as final Markdown when it is complete.
- **Context bar:** full means the point where the conversation is shortened. Yellow from 70 %, red from 90 %. It is in
  the summary and under the prompt. With auto-compact off there is only a number.
- **`/trace`** prints the last response's whole trace again.
- **A new chat** starts with a picture of a loris, the model, the mode and the folder. A narrow window gets the words only.

### C2. How

```
library events ──→ TraceRecorder ──→ Trace (plain data) ──→ trace_view (lines) ──→ ResponseView ──→ terminal
 (every agent)       (an EventSink)                                                 printed, or in the live region
```

- The recorder is passed to `open_loris` and joins the `EventDispatcher`. The events already have the agent's path,
  tokens, cost, times and success, so the library does not change. LangGraph's stream still brings the reply text.
- **One live region** at the bottom: the end of the unfinished text, the running steps and the summary so far. It is
  always lower than the window.
- At an approval the region is closed, the question asked, and a new one opened.
- The trace is for display. It holds the last response only, in memory and not in the chat file, so after a restart a
  stored turn shows its tool calls without times.
- `run` keeps its plain lines: they go to scripts.
- Everything a model, file or command wrote goes through `printable` first.

### C3. Files

| File in `terminal/` | Holds |
|---|---|
| `trace.py`, `trace_recorder.py` | The steps as plain data; from events to steps |
| `trace_view.py` | A step as a line of text, pure |
| `summary_line.py`, `context_bar.py` | The last line and the bar, pure |
| `live_region.py` | What still changes, as something to draw |
| `response_view.py` | When something is printed. The only user of `rich.live.Live` |
| `look.py`, `banner.py` | Every colour and icon; the greeting |
| `screen.py` | Everything else that is shown |

### C4. Tests

`test_terminal_trace.py`: events to the exact lines, a refused and a failed call, nested agents, a call that stops for the
user, a narrow window, no Unicode, control characters. `test_terminal_chat.py`: whole chats with approvals and Ctrl+C. The
pictures were looked at in a real Windows console with the local model.

## 6. Order of work

| Step | Piece | Done when |
|---|---|---|
| 1 | A: modes, safety floor | Tests of A4; README table |
| 2 | B2: decisions through the config, nothing else new | Every existing approval test still passes |
| 3 | B: worker, prompt, B4 | Tests of B5 |
| 4 | Adversarial review of A and B | Findings fixed |
| 5 | C: recorder and view | Tests of the tree and its picture |
| 6 | C: live region, streaming text, last line, `/trace` | Chat tests, and a look in a real terminal |
| 7 | One free run with local Qwen4 that needs a worker | It delegates, asks, and the main context stays small |
| 8 | Adversarial review of C; READMEs and the main plan | Findings fixed |

**Left out on purpose:** workers side by side, workers that start workers, rules by command pattern, custom themes.
