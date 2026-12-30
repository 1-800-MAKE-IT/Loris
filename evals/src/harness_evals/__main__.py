"""Runs the ``harness-evals`` command as ``python -m harness_evals``.

Contract
--------
``python -m harness_evals ARGUMENTS`` does what ``harness-evals ARGUMENTS`` does.

It exists because some Windows machines block newly built command files (Application Control),
while Python itself is allowed.

This module does NOT define any command (``cli.py`` does).
"""

from harness_evals.cli import main

if __name__ == "__main__":
    main(prog_name="harness-evals")
