"""Runs the ``coding-harness`` command as ``python -m coding_harness``.

Contract
--------
``python -m coding_harness ARGUMENTS`` does what ``coding-harness ARGUMENTS`` does.

It exists because some Windows machines block newly built command files (Application Control),
while Python itself is allowed.

This module does NOT define any command (``cli.py`` does).
"""

from coding_harness.cli import main

if __name__ == "__main__":
    main(prog_name="coding-harness")
