# base-harness

Reusable, production-ready agent building blocks in vanilla LangGraph, for any model provider. The
library has its own message format, and each provider translates it at the edge, so the same agents run
on Claude (the Anthropic API or Amazon Bedrock), OpenAI, DeepSeek or a model on your own machine.
One YAML file chooses the provider and lists its models.

## Run the example

It answers a question about a small sales database, calls the real model and costs money.
Give your provider's credentials first, as the variables of `.env.example` in your shell (Bedrock can
use an AWS profile instead).

```
uv sync --locked
uv run harness-graphs create-sample-database sales.sqlite
uv run harness-graphs run "Which region sold the most units?" --provider-config graphs/configs/providers/anthropic.yaml --database sales.sqlite
```

`graphs/README.md` explains the workflow, and `evals/README.md` how to judge its reports.

## Use it in your own project

You need Python 3.13 or newer. Clone this repository next to your project and add the library to it:

```
uv add --editable ../base_harness
uv add --editable ../base_harness/evals     # only for evals; it brings the example workflow too
```

`src/base_harness/README.md` has the shortest complete agent, with and without a real model.

## Work on the code

No test calls a real model.

```
git config core.hooksPath .githooks     # once per clone: prompt-version hooks
uv run ruff format && uv run ruff check
uv run python -m mypy
uv run python -m pytest
```

## Where things are

```
src/                the library; src/README.md explains the whole system, and
                    src/base_harness/README.md maps every package
graphs/             an example three-stage workflow and its CLI, harness-graphs
evals/              AI-as-a-judge evals of that workflow, harness-evals
tests/              library tests: unit, integration (fake model server), architecture
docs/               architecture.md (in brief, and the coding rules), contracts/ (exact API of each package),
                    blueprint.md (design decisions), plan.md (principles, checks)
conftest.py         the safety net that keeps every test off the real providers
```

## The agents

Every agent ends in output validated by a Pydantic model.

| Class | What it does |
|---|---|
| `ReactAgent` | Calls tools until it emits its output |
| `GatedReactAgent` | The same, with one verifier call that approves the output or sends feedback once |
| `SupervisorAgent` | Delegates to subagents, each of which is any agent |

## Design patterns

Keep to these when you change anything:

- **Dependency injection.** Collaborators arrive through constructors. Only a composition
  root (`open_harness`, `graphs/.../composition.py`) builds them; there are no globals.
- **Composition over inheritance.** The three agent classes wrap one `AgentLoop`.
- **Config is one YAML file per Pydantic model,** loaded with `base_harness.config`. A wrong
  config crashes with the raw error. A default is written once, on its field.
- **Errors teach the model, or crash.** Invalid tool arguments, invalid output and recoverable
  tool errors go back to the model as feedback. Everything else propagates.
- **One cascade.** `thread_id`, run overrides and the run budget travel in LangGraph's
  `RunnableConfig` to every agent and subagent. Nothing mutates it.
- **Events, not logging calls.** Code emits typed events; sinks turn them into the trace,
  the metrics and the JSONL file.
- **Layers.** Imports go downwards only, and an architecture test enforces it.

## Where to start

- Understand the system: [`src/README.md`](src/README.md). Every main folder has its own README too.
- Build a workflow: copy the shape of `graphs/src/harness_graphs/composition.py`.
- Add an agent, tool, prompt or skill: the README in that package has the steps.
- Change the library: read `CLAUDE.md`, then the page in `docs/contracts/` whose title names the
  package.

## Privacy

The library sends prompts only to the configured provider, but it writes run data in plain
text: the checkpoint file holds whole conversations, an eval report holds the full answers, and the JSONL
file, and the log at `full` trace verbosity, hold previews.
Keep those files out of git. LangChain can also upload every run to LangSmith: it does so when
`LANGSMITH_TRACING`, `LANGCHAIN_TRACING` or either name with `_V2` is `true` in your environment.
Nothing here sets them.
