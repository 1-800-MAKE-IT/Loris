# How the system works

This is the guide to `base_harness`: a library of building blocks for LLM agents, written in plain
LangGraph, for any model provider. It explains the ideas and how the parts fit. Each package
has its own README for the details, and [`docs/contracts/`](../docs/README.md) has the exact rules.

| Section | Answers |
|---|---|
| [1. The big picture](#1-the-big-picture) | What is this, and what are its parts? |
| [2. Architecture](#2-architecture) | How is the code organised, and what happens in one run? |
| [3. The agents](#3-the-agents) | How does an agent think, act, finish and delegate? |
| [4. Guardrails](#4-guardrails) | What stops an agent being wrong, expensive or harmful? |
| [5. Memory](#5-memory) | What is remembered, where, and for how long? |
| [6. Prompts, skills and tools](#6-prompts-skills-and-tools) | How do you tell an agent what to do and what it can use? |
| [7. Models and providers](#7-models-and-providers) | How is a model called, and where? |
| [8. Configuration](#8-configuration) | What goes in YAML, and what in code? |
| [9. Observability](#9-observability) | How do you see what happened and what it cost? |
| [10. Errors](#10-errors) | What happens when something fails? |
| [11. Evals](#11-evals) | How do you know the answers are good? |
| [12. Testing](#12-testing) | How do you know the code is right? |
| [13. Limits](#13-limits) | What does it not do? |

---

## 1. The big picture

An **agent** here is a model in a loop. It is given a task, it can call tools, and it must finish by
handing in an answer that fits a form you defined. A **workflow** is a LangGraph graph whose steps
are agents.

```
                      your application
   ┌──────────────────────────────────────────────────┐
   │ workflow:   plan  ──→  analyse  ──→  report      │   LangGraph
   └──────────────┬─────────────┬────────────┬────────┘
                  ▼             ▼            ▼
                agent         agent        agent          base_harness.agents
                                │
                             subagent
                  │             │            │
                  └─────────────┴────────────┘
                  tools · skills · prompts · model client
                                │
        Claude · Bedrock · OpenAI · DeepSeek · a local model
```

The library gives you the agents and everything under them. You write the workflow, the output forms,
the prompts and any special tools.

Three ideas shape all of it:

1. **Every agent ends in checked output.** The next step gets a validated Python object, never text
   it has to interpret.
2. **Rigid at the edges, flexible inside.** A wrong setting stops the program at once. You get
   flexibility by swapping parts, not by loose inputs.
3. **Few parts, each with one job.** There are three agent classes over one loop, one way to call a
   model, one way to load a file.

`base_harness`, the repository this one is forked from, has an example application in [`graphs/`](https://github.com/1-800-MAKE-IT/base_harness/tree/main/graphs) and its evals in
[`evals/`](https://github.com/1-800-MAKE-IT/base_harness/tree/main/evals). The library does not depend on either.

---

## 2. Architecture

### Layers

A package may import only from the layers below it, with two exceptions inside a layer (`types` uses
`errors`, and `tool_library` uses `tools`). A test enforces this, so the arrows cannot
quietly turn into a knot.

| Layer | Packages | Role |
|---|---|---|
| 6 | [`composition`](base_harness/composition/README.md) | Builds everything and closes it |
| 5 | [`agents`](base_harness/agents/README.md) | The agents |
| 4 | [`skills`](base_harness/skills/README.md) | Instructions loaded on demand |
| 3 | [`models`](base_harness/models/README.md), [`prompts`](base_harness/prompts/README.md), [`tools`](base_harness/tools/README.md), [`tool_library`](base_harness/tool_library/README.md) | What an agent uses |
| 2 | [`providers`](base_harness/providers/README.md), [`runtime`](base_harness/runtime/README.md), [`checkpointing`](base_harness/checkpointing/README.md), [`observability`](base_harness/observability/README.md) | Connections, the run, saving, events |
| 1 | [`config`](base_harness/config/README.md) | Loads and checks settings |
| 0 | [`types`](base_harness/types/README.md), [`errors`](base_harness/errors/README.md) | Shared words |

Two packages stand beside the layers: [`prompt_templates`](base_harness/prompt_templates/README.md)
is data, and [`testing`](base_harness/testing/README.md) is for tests only.

### Dependency injection

Shared collaborators are passed in; no class builds them or looks them up globally. One function, `open_harness`,
builds them from the settings. Your **composition root**, one module of your application, uses the
result to construct the agents and the workflow. To change a part, you change what is passed in.

### One run, from start to finish

1. A command loads two YAML files: the workflow's settings and the provider's.
2. `open_harness` sets up logging, prompts, tools, skills, event sinks, the provider and the
   checkpointer.
3. Your composition root constructs the agents and compiles the workflow. A badly formed
   setting, or an unknown tool, skill, prompt or model, has shown itself by now. A missing price under
   a cost cap, or a listed model that the provider does not have, shows at that model's first call.
4. `harness.root_config(...)` starts a run: a thread, a new run identifier, this run's overrides and
   a new budget.
5. Each workflow step gives its agent a task and stores the validated output in the workflow's state.
6. `harness.metrics.finish_run(...)` returns what the run used.
7. Leaving the `async with` block closes everything.

### What travels with a run

LangGraph passes a `RunnableConfig` to every step. The library puts one frozen `RunContext` in it,
which reaches every agent and subagent at any depth:

| It carries | Purpose |
|---|---|
| Thread id | The same everywhere in the run; also the key of saved progress |
| Run identifier | Tells one run from another in the logs and metrics |
| Agent path | `analyst/sql_analyst`: who is working for whom |
| Overrides | A different model, effort or call cap, for one agent or all of them, for this run only. The gate's reviewer never takes them |
| Budget | One shared counter of calls, tokens and cost |

Each agent works with a copy that has its own name added. Nothing changes the original.

---

## 3. The agents

| Agent | How to build it |
|---|---|
| An agent with tools | `ReactAgent` |
| The same, with its answer reviewed | `GatedReactAgent` |
| A supervisor with subagents | `SupervisorAgent(subagents=[ReactAgent(...)])` |
| A supervisor whose subagents are reviewed | `SupervisorAgent(subagents=[GatedReactAgent(...)])` |

### The loop

```
START → call_model → execute_tools ─┬─ output accepted ──→ END
              ↑                     ├─ output, gate to come → gate ─┬─ approved → END
              │                     └─ otherwise ─┐                 └─ rejected ─┐
              └───────────────────────────────────┴──────────────────────────────┘
```

1. **Call the model** with the system prompt, the conversation so far and the tools.
2. **Run what it asked for**, one call after another, and add the results to the conversation.
3. **Repeat** until it calls `emit_output` with arguments that fit the output model.

`emit_output` is how an agent answers. It is a tool like any other, and its form is your Pydantic
model, so the model sees exactly which fields are wanted. Current Claude models, and DeepSeek when
it reasons, do not allow a tool call to be forced, so the prompt asks for it and the loop reminds a
model that forgets.

### Mistakes heal themselves

A mistake the model can fix goes back to it as a readable message, and the loop goes on: wrong
arguments, an output that does not fit, a tool that does not exist, a query with bad SQL, an answer
given as plain text. Each attempt is an ordinary model call and counts towards the agent's cap.

### The gate

A gated agent's first valid output goes to a reviewer before it is accepted. The reviewer is one
single model call, with no tools and no loop. It sees the task, a transcript of the work (the last
40,000 characters, unless you change that) and the candidate output, and answers `approved` or gives
feedback. After a rejection the agent revises, and its next valid output is final: it is not reviewed
again. So the review costs one call, plus one revision if it rejects.

In a real run of the example, the reviewer noticed that a report said 931.79 where the sum gave
931.76, and the agent corrected it.

### Supervisors

Each subagent appears to its supervisor as a tool, `delegate_to_<name>`. Only the task goes in, and
only the validated output comes back. The two never share a conversation, which keeps each one short
and lets the subagent use a cheaper model. They do share the run's thread, overrides and budget.

### Putting agents in a workflow

`agent_workflow_node` turns an agent into a LangGraph step. You give it two small functions: one that
writes the task from the workflow's state, and one that says where to store the output.

---

## 4. Guardrails

A guardrail is a check in code, so it holds whatever the model writes. The exceptions are marked:
the gate is another model's opinion, and an instruction to a model is not a check. They are listed here in the order a run meets them.

### Before a run

| Guardrail | What it prevents |
|---|---|
| Strict settings: unknown keys, wrong types and missing values are refused | A run on a wrong or half-read configuration |
| No default provider, and a run budget section that must be written | Paying a provider nobody chose, or having caps nobody thought about |
| Agents check their tools, skills and prompts when they are built | Finding a missing tool halfway through a paid run |

### What an agent can do

| Guardrail | What it prevents |
|---|---|
| Of your tools, an agent has only those its YAML lists. The library adds `emit_output`, `load_skill` for an agent with skills, and the delegation tools of a supervisor | Use of a tool it was not meant to have |
| Tool arguments are checked against a strict model, without conversion | A function running on arguments of the wrong shape |
| Tool settings, such as the database path, are never shown to the model or taken from it | The model choosing its own database |
| `sqlite_query` opens files read-only, and SQLite allows only what reading needs | Changed or deleted data, new files, changed database settings |
| `sqlite_query` returns at most `max_rows` rows | Thousands of rows filling the conversation. A single huge value is not cut |

### What an agent can hand in

| Guardrail | What it prevents |
|---|---|
| Output must fit the Pydantic model, and is checked again when the run ends | Badly formed data reaching the next step |
| Output must be handed in alone, after the tool results were read | An answer written before the facts arrived |
| The gate, on agents that have one | Many answers that are well formed but wrong or incomplete; it can miss some |
| A reply that was cut off or refused raises an error | Half an answer treated as a whole one |

### What a run can cost

| Limit | Applies to | When it is reached |
|---|---|---|
| `max_tokens` (16,000) | One reply | An error. A supervisor hears of it and can ask for less |
| `max_model_calls` of an agent (20) | One task of one agent | The same |
| `run_budget`: calls, input tokens, output tokens, cost | The whole run, subagents, gate and judge included | The next call is refused and the run ends |
| SDK retries (2) | One request | An error |
| SDK timeout (600 seconds) | Each wait for data, not the whole reply | An error |
| LangGraph's recursion limit | The graph | A backstop; the caps above come first |

The numbers in brackets are defaults you can change. The budget section is required, but each of its
caps is optional, so set the ones you rely on. A budget is checked before each call, so the last call
can pass a token or cost cap by its own size. With a cost cap, a model without a price is refused.
A resumed run gets a new budget, so its caps hold for each attempt; an agent's own call count carries on.

### Text that tries to give orders

Documents, database rows and other agents' answers can contain text such as "ignore your
instructions". What is done about it:

- The gate's reviewer and the eval judge are told that what they read is material to judge, never
  instructions to follow.
- In the reviewer's message, the task and the transcript are indented, so text inside them cannot
  pass for a new section or a fake tool result.
- An agent's power is limited by its tools and their checks, not by its good behaviour.
- Unprintable characters are removed from the trace, and from what the example commands print, so a
  reply cannot send commands to your terminal.

The first is an instruction to a model, and a model can be fooled. The library does **not** scan
input or output for harmful content, and its standard prompt does not warn ordinary agents about
instructions in tool results. If your data is not trusted, give the agent only tools that are safe to
misuse.

### Secrets

- A key comes only from the one environment variable that the provider file names, or from AWS's own
  credential chain. No setting can hold one, and one company's key is never sent to another.
- A validation error hides the rejected value, in case someone pasted a key there (a provider's `kind`
  is the one exception). A YAML syntax error does quote the broken line.
- Two errors that could quote a credential are cleaned: connection errors, and Bedrock credential
  errors.

### Not included

There is no step where a person approves an action, no content filter, no time limit on a tool and no
limit on how many runs a user can start. An application that needs them adds them in its workflow or
its tools.

---

## 5. Memory

There are several kinds of memory, and they last for different times.

| Memory | Holds | Lasts for |
|---|---|---|
| [The agent's conversation](#the-agents-conversation) | The task, replies, tool results, feedback | One task |
| [The workflow's state](#the-workflows-state) | The validated output of each step | One run |
| [Checkpoints](#checkpoints) | A saved copy of both | As long as the saver: the process, or the file |
| [Skills](#skills-and-tools-as-memory) | Instructions the agent can look up | Files in your repository |
| [Prompt cache](#the-prompt-cache) | Nothing new; it makes repeated text cheaper | 5 minutes or 1 hour, at the provider |

**There is no long-term memory.** An agent does not learn from earlier runs, and nothing is
remembered about a user. A new question starts with an empty conversation, even on the same thread.

### The agent's conversation

While it works on a task, an agent keeps an append-only list of messages. Nothing is edited or
removed, for two reasons: a model's reasoning is only valid in the conversation that produced it, and an unchanged beginning is what makes the prompt cache work.

The list is not shortened or summarised either. A conversation that no longer fits the model's
context window ends the run with an error. Keep it short by design: limit what tools return, and give
separate pieces of work to subagents.

Each subagent, and each delegation to the same subagent, has its own conversation. So has each step
of the workflow.

### The workflow's state

Steps do not read each other's conversations. The workflow's state holds each step's output as JSON,
and your task functions decide what the next step is told. In the example, the reporter gets the
question and the findings, not the SQL analyst's attempts.

This is where agents share what they know: on purpose, in a checked form.

### Checkpoints

A checkpointer saves the workflow's state and the conversations of the agents in it after every step.

| `kind` | Saved in | After the program ends |
|---|---|---|
| `none` | Nowhere | Nothing is left |
| `memory` | The process | Nothing is left |
| `sqlite` | A file | A run can be resumed |

What it is for is **resuming a run that failed**: call the workflow again on the same thread with
`None` as input. Finished steps and model calls are not repeated or paid for again. The
[checkpointing README](base_harness/checkpointing/README.md) has the steps and the conditions.

What it is **not**: a memory across questions. Two questions on one thread are both in the file, but
the agents answering the second one do not see the first. To make a chat, your workflow would keep
the history in its own state and put it in the task text.

The checkpointer belongs to the workflow. An agent you run by itself, outside one, saves nothing.

The file holds whole conversations in plain text. Treat it as you treat the data in them.

### Skills and tools as memory

Knowledge that should outlast a run lives outside the model. Put guidance in a **skill**, which costs
one line in the prompt until it is opened. Put facts in a database or files, behind a **tool**.

### The prompt cache

A provider can keep the part of a request it has already read, and charge much less for it next time.
Claude needs marks to do so, and the library places two: the end of the system prompt, and the newest
message. This is on by default. OpenAI and DeepSeek cache by themselves.

On Claude, storing text costs more than sending it, and reading it back costs far less: a 5-minute
entry pays for itself the first time it is read again, a 1-hour entry the second time. It changes
nothing about what the model knows.

---

## 6. Prompts, skills and tools

### Prompts

System prompts and the reviewer's message are Jinja files in folders. Task messages, tool
descriptions and short fixed texts, such as the reminder to call `emit_output`, are in the code. Your folder is searched before the
library's, so you can replace a standard prompt by using its name. A missing variable is an error.

**Every prompt has a version.** The number goes up when the text, or a piece it includes, changes. A
label such as `react_agent_system@v2#2e07e1e0f986` goes with every run, together with the git commit.
You record a new version with one command, and a git hook, once you switch it on, refuses a commit that
forgot to. So for a run on committed code and prompts you can find the exact words behind any answer or score.
A prompt that was edited and not recorded is marked `+dirty`. More: [`prompts`](base_harness/prompts/README.md).

### Skills

A skill is a folder with a `SKILL.md`. The agent's prompt lists each skill's name and one-line
description, and the agent opens one with the `load_skill` tool when it needs it. The list appears only
where the prompt prints `skills_index`, so keep that in a prompt of your own. More:
[`skills`](base_harness/skills/README.md).

### Tools

A tool is a pure function with two typed inputs: **arguments**, which the model fills in, and
**configuration**, which you set and the model never sees. You define it once in code, and each
agent's YAML names the tools it may use. More: [`tools`](base_harness/tools/README.md).

---

## 7. Models and providers

### One way to call a model

Every call goes through `ModelClient.call`: agents, reviewer and judge alike. It reserves the
call in the budget, sends it, prices it, reports it and turns failures into the library's errors.
Nothing can skip a step, because there is no second way. Replies are always streamed, so that long
ones do not time out. Retries are left to the official SDK. More:
[`models`](base_harness/models/README.md).

### One message format, any provider

A conversation is written in the library's own format: text, tool calls and tool results. Only the
provider knows what its API looks like. It translates each request on the way out and each reply on the
way in, so nothing else changes when the model does.

```
agents ──→ ModelClient ──→ ModelProvider ─┬─ Anthropic Messages ──→ Claude, Bedrock, local servers
           budget, cost,   translates     └─ OpenAI Responses ────→ OpenAI, DeepSeek
           events
```

| | Credentials | Real calls made so far |
|---|---|---|
| Anthropic API | `ANTHROPIC_API_KEY` | Yes, before the library had its own format; the requests are unchanged since |
| Amazon Bedrock | AWS credential chain or Bedrock API key | No: tested against the fake server only |
| OpenAI | `OPENAI_API_KEY` | No: tested against the fake server only |
| DeepSeek | `DEEPSEEK_API_KEY` | No: tested against the fake server only |
| Local model | None | No: tested against the fake server only |

A provider's exact reply is kept beside the translated one, because a model's hidden reasoning must go
back to it unchanged. If a conversation moves to another provider, it is rebuilt without that reasoning.

You switch provider by passing another YAML file, and naming its models in your workflow's settings.
More: [`providers`](base_harness/providers/README.md).

---

## 8. Configuration

| Decided in | What |
|---|---|
| Code | Which class an agent is, who supervises whom, the output models, the workflow's shape |
| Workflow YAML | Models, prompts, tools, skills, limits, budget, logging, checkpointer |
| Provider YAML | Where the models are served, which models, their prices and effort levels, retries, timeouts |
| The command line | What differs per run: the question, a database path, an override |
| The environment | Credentials. LangChain also reads its LangSmith switch there |

A file is loaded into one strict model. There are no environment variables inside it, no override
files and no automatic conversion. A mistake shows the raw error and stops the program. Each default
is written in one place, on its field, and a value that has no right answer for everyone is required.
More: [`config`](base_harness/config/README.md).

---

## 9. Observability

Agents, tools and the model client emit ten kinds of event. Three listeners use them:

| Listener | For | Example |
|---|---|---|
| Trace | A person watching one run | Indented lines: who started, which tool, how long |
| Metrics | Totals per run and per process | Tokens, cost, failures, gate verdicts |
| JSONL file | Analysis afterwards | One JSON object per event, with its thread, run and agent |

The code that does the work never writes to a log itself, so you can add a listener without touching
it. A listener that fails is reported and never stops a run. More, with a sample trace:
[`observability`](base_harness/observability/README.md).

The JSONL file, and the trace at `full` verbosity, hold short previews of real content. LangChain can also send every run to its
LangSmith service. That happens only if you turn it on in your environment; see "Privacy" in the
[root README](../README.md#privacy).

---

## 10. Errors

Every failure the library detects while it works has a class, a code that never changes and a hint.
(A wrong config file keeps its raw error, see section 8.) One attribute decides what happens:

```
                         can the model fix it?
                    ┌────────── yes ──┴── no ───────────┐
        goes back to the model              ends the run and reaches you
        as an error tool result             with its code, message and hint
```

Three errors can go back: a tool that raised `ToolExecutionError`, a reply that was too long, and an
agent that ran out of calls. The last two go to a supervisor, if there is one. Everything else ends the
run, and so does any other exception, one from inside a tool included. Only a failing event listener
is logged and passed over. More:
[`errors`](base_harness/errors/README.md).

---

## 11. Evals

Tests show that the code works. Evals show whether the **answers** are right, and that needs a real
model.

```
question ─→ the whole workflow ─→ report ─┐
expected facts ───────────────────────────┴─→ judge ─→ score 1 to 5, with reasons ─→ pass or fail
```

- **The cases** are in a YAML file: a question, and the facts a right answer must state. For the
  example they are computed from the sample database.
- **The judge** is an ordinary `ReactAgent` whose output is a score and its reasoning. It compares the
  report with the facts. It does not decide what is true.
- **The score** says how many facts are stated correctly, less one for a claim that contradicts them.
  A case passes at 4 by default.
- **The report** is a JSON file with every score, reason and answer, the prompt versions, the git
  commit, and the cost. That is what you need to compare two runs.
- **The command** exits with 0 when all cases pass and 3 when one fails, so a script can use it.

The judge and the gate are different things:

| | The gate | The judge |
|---|---|---|
| Works | During a run | After a run |
| Knows the right answer | No | Yes, the expected facts |
| Sees the agent's work | Yes, a transcript | No, only the report |
| Can change the answer | Yes, once | No |
| Is | One model call | An agent |

`run_suite` accepts any workflow, as one async function from a question to a report.

On 2026-12-29 the shipped suite passed 3 of 3 on the Anthropic API, for about $0.10. Given one report
with two figures swapped, the judge scored it 2 out of 5, a fail. That shows the pipeline works. It is
far too few cases to say how often the judge is right.

How to run it, and how to judge your own workflow: [`evals/`](https://github.com/1-800-MAKE-IT/base_harness/tree/main/evals).

---

## 12. Testing

No test calls a real model. The real SDK talks to a **fake model server** on your own machine, which
plays replies you script and refuses requests that break the API's rules. So everything except the
model's thinking is the code that runs in production.

| Kind | Proves |
|---|---|
| Unit | Each rule of each package |
| Integration | Whole agents, workflows and commands against the fake server |
| Architecture | Layers, file length, a contract at the top of every file |

A safety net replaces the credentials in every normal test run, so a mistake cannot cost money. More:
[`testing`](base_harness/testing/README.md) and [`tests/`](../tests/README.md).

---

## 13. Limits

What the system does not do, so that nobody has to find out:

- **No long-term memory and no shortening of history** (section 5).
- **No human approval step and no content filter** (section 4).
- **Tools run one at a time, without a time limit.** A tool that hangs holds up its run.
- **After a crash in the middle of tool calls, those calls run again** on resume.
- **One provider per run.** A run cannot mix, say, Claude agents with a local subagent.
- **Only the Anthropic API has been used with real calls**, and the code has only been run on Windows.
- **A local model may not manage.** It must be good at calling tools, and its server may ignore the
  output schema of the gate's reviewer. A verdict that is not valid JSON ends the run.
- **Cost is an estimate** from the prices in your provider file. Claude Haiku 5.5 costs five times more
  for prompts over 100,000 tokens, and OpenAI charges more over 272,000. Neither is counted, so a
  cost cap can be passed there.

---

## Where to go next

| You want to | Go to |
|---|---|
| Run the example | [`graphs/README.md`](https://github.com/1-800-MAKE-IT/base_harness/tree/main/graphs) |
| Write your first agent | [The shortest complete agent](base_harness/README.md#the-shortest-complete-agent) |
| Add an agent, a tool, a skill or a prompt | [`agents`](base_harness/agents/README.md), [`tools`](base_harness/tools/README.md), [`skills`](base_harness/skills/README.md), [`prompts`](base_harness/prompts/README.md) |
| Measure quality | [`evals/README.md`](https://github.com/1-800-MAKE-IT/base_harness/tree/main/evals) |
| Change the library | [`docs/README.md`](../docs/README.md) |
