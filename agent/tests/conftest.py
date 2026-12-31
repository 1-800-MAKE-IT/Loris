"""Shared by the tests of the coding harness.

Contract
--------
Fixture:
- ``link_folder`` -> ``(link, target) -> None``: makes the folder ``link`` lead to ``target``. On
  Windows it makes a junction, because a symbolic link there needs special rights. Python's own
  temporary-folder cleanup removes a junction without touching its target.

The repository's root ``conftest.py`` keeps every test offline.
"""

import sys
from collections.abc import Callable
from pathlib import Path

import pytest

if sys.platform == "win32":
    import _winapi


@pytest.fixture
def link_folder() -> Callable[[Path, Path], None]:
    def link_to(link: Path, target: Path) -> None:
        if sys.platform == "win32":
            _winapi.CreateJunction(str(target), str(link))
        else:
            link.symlink_to(target, target_is_directory=True)

    return link_to
