"""``harness_evals``: measures the coding harness on SWE-bench Verified.

Contract
--------
Four commands (``cli.py``): ``fetch`` downloads the tasks, ``run`` solves and grades a suite of
them, ``diagnose`` lets an agent explain each failure, and ``report`` compares runs.

Modules, lowest first:
- ``evaluation_settings.py``: the suites and every limit; ``benchmark_tasks.py``: the tasks;
- ``docker.py`` and ``container_workspace.py``: containers, and the harness's tools inside one;
- ``run_records.py`` and ``conversation_text.py``: what is kept of a run;
- ``solving.py``, with ``repository_changes.py``, and ``grading.py``: the paid and the free half of
  a task, in separate containers; ``judge/`` is the image that reads the test logs;
- ``suite_run.py``: a whole suite; ``benchmark_check.py``: whether the benchmark works here;
- ``diagnosis.py`` and ``report.py``.

The coding harness never imports this package, and knows nothing about the benchmark.
"""
