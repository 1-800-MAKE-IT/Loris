"""Runs the ``loris`` command as ``python -m loris``.

Contract
--------
``python -m loris ARGUMENTS`` does what ``loris ARGUMENTS`` does.

It exists because some Windows machines block newly built command files (Application Control),
while Python itself is allowed.

This module does NOT define any command (``cli.py`` does).
"""

from loris.cli import main

if __name__ == "__main__":
    main(prog_name="loris")
