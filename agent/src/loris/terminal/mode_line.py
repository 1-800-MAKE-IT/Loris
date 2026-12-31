"""The approval mode as the user sees and changes it at the message prompt.

Contract
--------
- ``MODE_MEANINGS``: what each mode asks about, in a few words, from the most careful to the
  freest.
- ``next_mode(mode) -> ApprovalMode``: the one that Shift+Tab goes to. It goes round the modes and
  never reaches ``auto``: nobody should turn every question off with one key. From ``auto`` it goes
  back to the most careful one.
- ``mode_line(mode, context) -> StyleAndTextTuples``: the line under the prompt, for
  prompt_toolkit: the mode, where ``auto`` is red, and the pieces of the ``context_bar``.

This module does NOT change the mode of a chat (``interactive_chat.py`` does), or decide what a
mode means (``conversation/permissions.py`` does).
"""

from collections.abc import Iterable, Mapping
from typing import Final

from prompt_toolkit.formatted_text import StyleAndTextTuples

from loris.conversation import APPROVAL_MODES, ApprovalMode

MODE_MEANINGS: Final[Mapping[ApprovalMode, str]] = {
    "plan": "only reads",
    "ask": "asks before commands and edits",
    "edits": "asks before commands",
    "auto": "asks about nothing",
}

_STYLES: Final[Mapping[ApprovalMode, str]] = {
    "plan": "ansiblue",
    "ask": "ansigreen",
    "edits": "ansiyellow",
    "auto": "ansired bold",
}
_COLOURS: Final = {
    "dim": "ansibrightblack",
    "green": "ansigreen",
    "yellow": "ansiyellow",
    "red": "ansired",
}
_ON_SHIFT_TAB: Final = tuple(mode for mode in APPROVAL_MODES if mode != "auto")


def next_mode(mode: ApprovalMode) -> ApprovalMode:
    """Return the mode after ``mode``."""
    if mode not in _ON_SHIFT_TAB:
        return _ON_SHIFT_TAB[0]

    return _ON_SHIFT_TAB[(_ON_SHIFT_TAB.index(mode) + 1) % len(_ON_SHIFT_TAB)]


def mode_line(mode: ApprovalMode, context: Iterable[tuple[str, str]]) -> StyleAndTextTuples:
    """Return the line that says which mode is on, and how full the context is."""
    return [
        (f"noreverse {_STYLES[mode]}", f"  {mode}"),
        ("noreverse ansibrightblack", f": {MODE_MEANINGS[mode]} (Shift+Tab changes it) · "),
        *((f"noreverse {_COLOURS[colour]}", text) for text, colour in context),
    ]
