# The benchmark

Measures the coding harness on [SWE-bench Verified](https://www.swebench.com/verified.html), and lets an agent
explain each failure. [The plan](../docs/loris-plan.md), section 11, says how the tasks were chosen, what counts
as done, and the rules against tuning on the tasks that measure it.

## Before the first run

1. Install and start Docker Desktop.
2. Download the tasks. The file is checked against the hash in `configs/evaluation.yaml`.

```
uv run python -m harness_evals fetch --benchmark evals/runs/tasks.json
```

3. Check the benchmark itself. This is free: the reference solution of each task must pass, an empty one must fail.

```
uv run python -m harness_evals run --check --suite practice --benchmark evals/runs/tasks.json --label check
```

## A run

**These two cost money.** They need the key in the environment, for example with `uv run --env-file .env`.

```
uv run --env-file .env python -m harness_evals run --suite development --benchmark evals/runs/tasks.json --label round-1
uv run --env-file .env python -m harness_evals diagnose --label round-1 --benchmark evals/runs/tasks.json
uv run python -m harness_evals report --label round-2 --against round-1        # free
```

- With a local model `run` is free. Add `--provider local --settings evals/src/harness_evals/configs/coding_qwen.yaml`,
  start its server first, and close other programs: the model and Docker need nearly all of 32 GB.
- Each task is solved in a container without a network, then graded in a new one by the benchmark's own script.
- Limits: 200 model calls and $0.25 a task, $5 a suite, $0.10 a diagnosis (`configs/evaluation.yaml`, `configs/coding_haiku.yaml`).
- The same command goes on with a run that was stopped. A task that was solved but not graded is only graded, which is
  free; an attempt that was stopped is kept as `<task>-stopped-1`, counts towards the limit and is made again. Commit the harness first: a run belongs to one commit.
- Everything is kept in `evals/runs/<label>/<task>/`, which git ignores: `attempt.json`, `result.json`,
  `conversation.txt`, `model.patch`, `grader.txt`, `tests.txt`, `diagnosis.json`.
- `diagnose` refuses the scored suite until `--harness-is-frozen`.
- Images are removed after each task. `--keep-images` keeps them for the next round, which saves the download and takes disk space.
