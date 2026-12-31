"""Judges one test log with the official code of SWE-bench. Runs in a container of its own.

Contract
--------
Reads one JSON object from its input: ``{"task": ..., "log": ...}``, the fields of the dataset and
everything the task's test script printed. Prints the official report of the task as one JSON
object on the last line. Its ``resolved`` is the score: every test that the reference solution
repairs passes, and none that passed before fails.

Exit code 0 when there is a report. Everything else, such as an unknown log parser, is an error of
the setup and says nothing about the solution.

This file is NOT imported by the package: ``grading.py`` runs it, through its image. That image is
the only place where the ``swebench`` package is installed.
"""

import json
import sys
from pathlib import Path

from swebench.harness.grading import get_eval_report
from swebench.harness.utils import make_test_spec


def main() -> None:
    """Judge the log on the standard input."""
    request = json.load(sys.stdin)
    task = request["task"]

    log_file = Path("/tmp/tests.log")
    log_file.write_text(request["log"], encoding="utf-8")

    # The code only looks at whether there was a patch: the log shows what it did.
    prediction = {"instance_id": task["instance_id"], "model_patch": ""}
    report = get_eval_report(make_test_spec(task), prediction, str(log_file), False)

    print(json.dumps(report[task["instance_id"]]))


if __name__ == "__main__":
    main()
