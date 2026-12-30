# base-harness-evals

**Job: measure whether the agents' answers are right, with a real model.** The tests prove that the
code works. Only an eval shows whether a prompt or a model gives good answers. This package asks a
workflow a list of questions and has a second model, the judge, score each answer.

Nothing imports this package. As shipped, it judges the example workflow in
[`graphs/`](../graphs/README.md).

## How it works

```
suite YAML ─→ for each case:  question ─→ the workflow ─→ report ─┐
                              expected facts ─────────────────────┴─→ judge ─→ score 1 to 5
           ─→ pass rate, usage and cost ─→ screen and JSON file
```

1. **A case** is a question and the facts a right answer must state. The facts of the shipped suite
   are computed from the sample database, so they are not a matter of opinion.
2. **The workflow** answers it in full, as it would for a user.
3. **The judge** is a `ReactAgent` that sees the question, the facts and the report. It does not see
   how the workflow got there. It must submit a score and its reasoning.
4. **The case passes** when the score reaches `pass_threshold`, 4 unless the suite says otherwise.

| Score | The report states |
|---|---|
| 5 | Every fact correctly |
| 4 | Most facts correctly |
| 3 | About half |
| 2 | Few |
| 1 | None |

A claim that contradicts the facts lowers the score by one. The judge is told that the report is
material to judge, so instructions hidden in it should be ignored.

Cases run one after another. Each has its own thread and its own budget, which its workflow and its
judge share.

## Run it

```
uv run harness-graphs create-sample-database sales.sqlite
uv run harness-evals run --suite evals/suites/sales_analysis.yaml --provider-config graphs/configs/providers/anthropic.yaml --database sales.sqlite --output eval_report.json
```

Skip the first command if you already have the database. The second calls the real model and costs
money: about $0.10 for the three shipped cases on the Anthropic
API (2026-12-29). All four options are required. To judge on another provider, change the judge's model
in the suite and the workflow's models too (see [`graphs/`](../graphs/README.md)).

```
region_most_units  score 5/5  PASS
revenue_change  score 5/5  PASS
top_category  score 5/5  PASS
pass rate: 100%
```

The calls, tokens and cost of each model follow.

| Exit code | Meaning |
|---|---|
| 0 | Every case passed |
| 3 | At least one case failed |
| 2 | The suite could not finish, or the command line was wrong |
| 1 | Something else broke, such as a wrong config file |

A case that cannot run stops the suite without a report. It is a fault, not a low score.

## Compare two runs

The JSON report holds what you need to explain a difference: every score with the judge's reasoning
and the full answer, the version of every prompt, the git commit (`-dirty` when the code had
uncommitted changes), and calls, tokens, time and cost per model.

Change one thing at a time, and remember that a model's answers vary: one run of three cases is a
check, not a measurement.

## What is in here

| Path | What it holds |
|---|---|
| `suites/sales_analysis.yaml` | The three shipped cases and the judge's settings |
| `src/harness_evals/suite_settings.py` | The model a suite file must fit |
| `src/harness_evals/runner.py` | Runs the cases; works with any workflow |
| `src/harness_evals/judge.py` | What the judge is shown and what it must return |
| `src/harness_evals/prompts/` | The judge's prompt, with the scoring rules above, and its version |
| `src/harness_evals/report.py` | The screen and JSON reports |
| `src/harness_evals/cli.py` | The `harness-evals` command; the only file that knows the sales workflow |
| `tests/` | The whole command against the fake model server |

## Judge another workflow

`run_suite` takes any workflow as one async function. Write a suite YAML:

```yaml
judge:
  name: judge
  description: Scores a report against the expected facts.
  model: {model_identifier: claude-sonnet-5-6}
  system_prompt: judge_system
cases:
  - case_id: top_region
    question: Which region sold the most units?
    expected_facts: [South sold the most units.]
```

Then write a command like `src/harness_evals/cli.py`, the only file here that knows the sales
workflow. Its core, inside `open_harness`:

```python
from langchain_core.runnables import RunnableConfig

from base_harness.config import load_settings
from harness_evals.report import render_report, write_report_json
from harness_evals.runner import evals_prompt_directory, run_suite
from harness_evals.suite_settings import EvalSuiteSettings

suite = load_settings(suite_path, EvalSuiteSettings)


async def answer_question(question: str, config: RunnableConfig) -> dict[str, object]:
    return (await my_agent.run(question, config)).output_json


result = await run_suite(suite, harness=harness, answer_question=answer_question)
```

This package installs the example workflow too, because its command judges it.
Add `evals_prompt_directory()` to the harness's prompt directories so the judge finds its prompt.

Exact API: [`docs/contracts/evals.md`](../docs/contracts/evals.md).
