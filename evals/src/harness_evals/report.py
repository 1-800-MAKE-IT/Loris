"""Turns the results of runs into a table.

Contract
--------
- ``report_text(run_folder, against=None) -> str``: one line per task with its outcome, how it
  ended, its cost, model calls, final context size and minutes, then the totals. With ``against``,
  another run's folder, each line also says what changed: ``fixed``, ``broken`` or nothing, and
  the difference in cost. Tasks that only one of them has are listed without a comparison.

One task run once is noise: the same harness can pass it today and fail it tomorrow. The table
shows what happened and draws no conclusion.

This module does NOT run or judge anything.
"""

from pathlib import Path

from harness_evals.run_records import RUN_FILE, RunRecord, TaskResult, read_record, results_of


def report_text(run_folder: Path, against: Path | None = None) -> str:
    """Return the table of a run, compared with another if given."""
    record = read_record(run_folder / RUN_FILE, RunRecord)
    results = results_of(run_folder)
    earlier = {} if against is None else {item.identifier: item for item in results_of(against)}

    lines = [
        f"{record.label}: suite {record.suite}, harness {record.harness_commit[:10]}, "
        f"{record.settings.main_model.model_identifier}",
        "outcome  ending       cost    calls  context  minutes  task",
        *(_line(result, earlier.get(result.identifier)) for result in results),
    ]
    passed = sum(result.passed for result in results)
    cost = sum(result.estimated_cost for result in results)
    lines.append(f"{passed} of {len(results)} passed, ${cost:.2f}")

    if earlier:
        passed_before = sum(result.passed for result in earlier.values())
        cost_before = sum(result.estimated_cost for result in earlier.values())
        lines.append(f"before: {passed_before} of {len(earlier)} passed, ${cost_before:.2f}")

    return "\n".join(lines)


def _line(result: TaskResult, before: TaskResult | None) -> str:
    """Return the line of one task."""
    line = (
        f"{'passed' if result.passed else 'failed':<8} {result.ending:<11} "
        f"${result.estimated_cost:.3f} {result.model_calls:>6} {result.context_tokens:>8} "
        f"{result.solve_seconds / 60:>8.1f}  {_short_name(result.identifier)}"
    )

    if before is None:
        return line

    change = {(False, True): "fixed ", (True, False): "broken "}.get(
        (before.passed, result.passed), ""
    )

    return f"{line}  {change}({result.estimated_cost - before.estimated_cost:+.3f})"


def _short_name(identifier: str) -> str:
    """Return ``vuls-ca3f6b1`` for an identifier of the benchmark."""
    project, _, commit = identifier.rpartition("__")[2].partition("-")

    return f"{project}-{commit[:7]}"
