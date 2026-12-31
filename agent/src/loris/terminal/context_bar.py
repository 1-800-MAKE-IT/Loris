"""How full the model's context is, as a small bar: ``context ███░░░░░░░ 28%``.

Contract
--------
``context_bar(tokens, limit, look) -> list[tuple[str, str]]``: the pieces of the bar, each with its
colour: ``dim``, or ``green``, ``yellow`` from 70 % and ``red`` from 90 %. At 100 % the conversation
is shortened. With a ``limit`` of ``None``, as when auto-compact is off, only the tokens.

It is plain data because two libraries draw it: Rich under a response (``summary_line.py``) and
prompt_toolkit under the prompt (``mode_line.py``).

This module does NOT draw or count tokens.
"""

from typing import Final

from loris.terminal.look import Look

_CELLS: Final = 10
_WARNING_SHARE: Final = 0.7
_URGENT_SHARE: Final = 0.9


def context_bar(tokens: int, limit: int | None, look: Look) -> list[tuple[str, str]]:
    """Return the pieces of the bar, each with its colour."""
    if limit is None:
        return [(f"context {tokens:,} tokens", "dim")]

    share = min(tokens / limit, 1.0)
    colour = "red" if share >= _URGENT_SHARE else "yellow" if share >= _WARNING_SHARE else "green"
    full = round(share * _CELLS)

    return [
        ("context ", "dim"),
        (look.full * full, colour),
        (look.empty * (_CELLS - full), "dim"),
        (f" {share:.0%}", colour),
    ]
