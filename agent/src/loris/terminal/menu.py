"""A small menu: arrow keys to move, Enter to pick.

Contract
--------
``async pick(rows, *, keys, start=0, input=None, output=None) -> Picked | None``:
- shows ``rows`` below the cursor, at most ``VISIBLE_ROWS`` at a time and fewer in a low window,
  with the one at ``start`` marked, and a line with the keys. It is gone from the screen when it
  ends;
- Enter returns ``Picked(index, "enter")``. ``keys`` are letters with what they do, such as
  ``{"d": "delete"}``: one of them returns the marked row with that letter;
- Esc, Ctrl+C and Ctrl+D return ``None``.

``rows`` must not be empty, and hold no control characters.

This module does NOT know what a row stands for.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from prompt_toolkit.application import Application
from prompt_toolkit.formatted_text import StyleAndTextTuples
from prompt_toolkit.input import Input
from prompt_toolkit.key_binding import KeyBindings, KeyPressEvent
from prompt_toolkit.layout import FormattedTextControl, Layout, Window
from prompt_toolkit.output import Output

VISIBLE_ROWS: Final = 10


@dataclass(frozen=True, slots=True)
class Picked:
    """The row the user chose, and the key they chose it with."""

    index: int
    key: str


async def pick(
    rows: Sequence[str],
    *,
    keys: Mapping[str, str],
    start: int = 0,
    input: Input | None = None,  # noqa: A002  # prompt_toolkit's own name
    output: Output | None = None,
) -> Picked | None:
    """Return what the user picks."""
    marked = start
    bindings = KeyBindings()

    # ---- Keys ----

    def move(event: KeyPressEvent) -> None:
        nonlocal marked
        step = -1 if event.key_sequence[0].key == "up" else 1
        marked = (marked + step) % len(rows)

    def choose(event: KeyPressEvent) -> None:
        key = event.key_sequence[0].key
        event.app.exit(result=Picked(marked, "enter" if key == "c-m" else str(key)))

    def cancel(event: KeyPressEvent) -> None:
        event.app.exit(result=None)

    for key in ("up", "down"):
        bindings.add(key)(move)

    for key in ("enter", *keys):
        bindings.add(key)(choose)

    for key in ("escape", "c-c", "c-d"):
        bindings.add(key)(cancel)

    # ---- What is shown ----

    def lines() -> StyleAndTextTuples:
        room = max(1, application.output.get_size().rows - 2)  # Below the prompt, above the keys.
        height = min(VISIBLE_ROWS, room)
        first = max(0, min(marked - height // 2, len(rows) - height))
        shown: StyleAndTextTuples = []

        for index, row in list(enumerate(rows))[first : first + height]:
            is_marked = index == marked
            style, mark = ("bold ansicyan", ">") if is_marked else ("", " ")
            shown.append((style, f"{mark} {row}\n"))

        hint = ["Up/Down", "Enter", *(f"{key} = {meaning}" for key, meaning in keys.items()), "Esc"]
        shown.append(("ansibrightblack", "  " + " · ".join(hint)))

        return shown

    application: Application[Picked | None] = Application(
        layout=Layout(Window(FormattedTextControl(lines, show_cursor=False), wrap_lines=False)),
        key_bindings=bindings,
        erase_when_done=True,
        input=input,
        output=output,
    )

    return await application.run_async()
