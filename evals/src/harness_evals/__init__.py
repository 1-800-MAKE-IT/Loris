"""``harness_evals``: measures the coding harness on SWE-bench Pro V2.

Contract
--------
Three commands (``cli.py``): ``run`` solves and grades a suite of tasks, ``diagnose`` lets an
agent explain each failure, and ``report`` compares runs.

Modules, lowest first:
- ``evaluation_settings.py``: the suites and every limit; ``benchmark_tasks.py``: one task;
- ``docker.py`` and ``container_workspace.py``: containers, and the harness's tools inside one;
- ``solving.py`` and ``grading.py``: the two halves of a task, in separate containers;
- ``run_records.py``: what is kept of a run; ``suite_run.py``: a whole suite;
- ``diagnosis.py`` and ``report.py``.

The coding harness never imports this package, and knows nothing about the benchmark.
"""
