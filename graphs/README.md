# base-harness-graphs

**Job: show the library doing real work.** This is an example application: a three-stage LangGraph
workflow that answers a question about a small sales database, with a command to run it. It is a
separate package that uses the library exactly as your own project would. The library does not know
it exists.

## The workflow

```
question → plan → analyse → report → answer
```

| Stage | Agent | What it does | Hands over |
|---|---|---|---|
| plan | `ReactAgent` | Turns the question into 1 to 5 data questions | `AnalysisPlan` |
| analyse | `SupervisorAgent` | Gives the data questions to its subagent and collects the answers | `Analysis` |
| (subagent) | `ReactAgent` | Writes SQL, runs it with `sqlite_query`, can open the `sql-style` skill | `SqlFindings` |
| report | `GatedReactAgent` | Writes the report; one reviewer call approves it or sends it back once | `Report` |

Each stage is a fresh agent. It gets the question and the previous stage's output, never the
previous stage's conversation. The agents run on Claude Sonnet 5.6 and the SQL subagent on the
cheaper Claude Haiku 5.5. What SQL it may run is described in
[`tool_library`](../src/base_harness/tool_library/README.md).

## Run it

Give your provider's credentials first: the variable its config file names, such as
`ANTHROPIC_API_KEY`, in your shell (or AWS credentials for Bedrock).

```
uv sync --locked
uv run harness-graphs create-sample-database sales.sqlite
uv run harness-graphs run "Which region sold the most units?" --provider-config graphs/configs/providers/anthropic.yaml --database sales.sqlite
```

Create the database once; the command refuses an existing file. `run` calls the real model and costs
money. It prints the report, then the tokens and cost of each
model.

| Option | Meaning |
|---|---|
| `--provider-config` | Required. `anthropic.yaml` or `bedrock.yaml`; the others need a change first, see below |
| `--database` | Required. The SQLite file to question |
| `--model` | Use this model for every agent and subagent in this run; the reviewer keeps its own |
| `--run-label` | A name for the run, shown in the trace |

A failure the library recognises is printed with a hint, and the command exits with 1.

### On OpenAI, DeepSeek or a local model

1. Change the five `model_identifier` lines of `src/harness_graphs/configs/sales_analysis.yaml` to
   models that the provider file lists, such as `gpt-6-2-sol` in `openai.yaml`.
2. Pass that file with `--provider-config`.

`--model` alone is not enough: the reviewer keeps the model of the YAML. For a local model, first put
the name of one you have pulled in `local.yaml`.

## What is in here

| Path | What it holds |
|---|---|
| `configs/providers/` | One YAML per provider: `anthropic`, `bedrock`, `openai`, `deepseek` and `local`. Each holds the connection, the models and their prices (add your own for Bedrock). Copy one for your project |
| `src/harness_graphs/composition.py` | Builds the agents and opens everything. **Start reading here** |
| `src/harness_graphs/configs/sales_analysis.yaml` | The settings of every agent, the budget and the checkpointer |
| `src/harness_graphs/workflow_settings.py` | The model that YAML must fit |
| `src/harness_graphs/output_models.py` | What each stage hands over |
| `src/harness_graphs/workflow_state.py`, `workflow_builder.py` | The workflow's state, its nodes and edges, and the task text of each stage |
| `src/harness_graphs/prompts/` | The SQL analyst's prompt, a shared fragment, and their versions |
| `src/harness_graphs/skills/sql-style/` | One skill: how to write SQL here |
| `src/harness_graphs/sample_database.py` | Creates the database, always with the same rows |
| `src/harness_graphs/cli.py` | The `harness-graphs` command |
| `tests/` | The whole workflow against the fake model server |

## Who decides what

| Decided in | What |
|---|---|
| Code (`composition.py`) | Which class each agent is, who supervises whom, what each one outputs |
| Workflow YAML | Models, prompts, tools, skills, limits, budget |
| Provider YAML | Where the models are served, which ones, and the prices |
| The command line | What differs per run: the question, the database, the model override |

## Build your own

Copy the shape: output models, a settings class with its YAML, a state, the task functions and
edges, then a composition root that joins them.

The sample database is part of the evals: their expected facts are computed from its rows. If you
change a row, recompute them in `evals/suites/`.

Exact API: [`docs/contracts/graphs.md`](../docs/contracts/graphs.md).
