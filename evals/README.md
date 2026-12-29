# base-harness-evals

AI-as-a-judge evals of the example workflow (`graphs/`). Each case of a suite asks the
workflow a question; a judge agent scores the report from 1 to 5 against the expected facts.

```
uv run harness-graphs create-sample-database sales.sqlite
uv run harness-evals run --suite evals/suites/sales_analysis.yaml --provider-config graphs/configs/providers/anthropic.yaml --database sales.sqlite --output eval_report.json
```

This calls the real model and costs money. The exit code is 0 when every case passed, 3 when
one failed, and 2 when the suite could not finish or the command line was wrong.

The JSON report also holds the version of every prompt used and the git commit
(`-dirty` when the code had uncommitted changes), so a score can be traced to what earned it.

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
