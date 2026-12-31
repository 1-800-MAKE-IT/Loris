"""Follows the current folder through a script, without knowing any real folder.

Contract
--------
``FolderTrack``:
- ``changes``: the words of every ``cd`` that holds now, in order; empty where the script began;
- ``follow(program, words) -> bool``: takes in one command, and says whether it was one that
  changes the folder: ``cd`` in the spelling of bash, ``cmd`` or PowerShell, ``cd -``, ``pushd`` and
  ``popd``;
- ``enter_subshell()`` and ``leave_subshell()``: for ``(`` and ``)``. What is changed between them
  is forgotten at the end.

This module does NOT read a script (``shell_commands.py``) or resolve a path
(``protected_places.py``).
"""

from collections.abc import Sequence
from typing import Final

_PUSHES: Final = ("pushd", "push-location")
_CHANGES_FOLDER: Final = frozenset({"cd", "chdir", "set-location", "sl", *_PUSHES})


class FolderTrack:
    """Where a script is, as the changes that led there."""

    def __init__(self) -> None:
        self.changes: tuple[str, ...] = ()
        self._previous: tuple[str, ...] = ()
        self._pushed: list[tuple[str, ...]] = []
        self._outside: list[tuple[str, ...]] = []

    def follow(self, program: str, words: Sequence[str]) -> bool:
        """Take in one command; return whether it was about the folder."""
        if program in ("popd", "pop-location"):
            self._go_to(self._pushed.pop() if self._pushed else self.changes)
            return True

        if program not in _CHANGES_FOLDER:
            return False

        if program in _PUSHES:
            self._pushed.append(self.changes)

        if "-" in words:
            self._go_to(self._previous)
        else:
            # Without a folder, it is the home folder.
            folders = [word for word in words if not word.startswith("-")] or ["~"]
            self._go_to((*self.changes, folders[-1]))

        return True

    def enter_subshell(self) -> None:
        """Remember where the script is."""
        self._outside.append(self.changes)

    def leave_subshell(self) -> None:
        """Go back to where the script was."""
        if self._outside:
            self.changes = self._outside.pop()

    def _go_to(self, changes: tuple[str, ...]) -> None:
        """Change the folder, and remember the one before."""
        self._previous, self.changes = self.changes, changes
