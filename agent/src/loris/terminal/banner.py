"""The picture of a slow loris that greets the user at the start of a new chat.

Contract
--------
- ``banner(*, model, mode, folder, width) -> rich.text.Text``: the loris on its branch, with the
  name of the program, the model, the approval mode and the folder beside it. When the window is
  too narrow for both, only the words.

It is plain ASCII, so every terminal can show it. Colours are laid over it by character: the fur,
the dark patches around the eyes, the eyes and the branch.

This module does NOT print, or decide when a chat is new (``interactive_chat.py`` does).
"""

from typing import Final

from rich.text import Text

from loris.terminal.tool_text import printable

_PICTURE_LINES: Final = (
    r"    .--.              .--.    ",
    r"   ( () '.-~~~~~~~~-.' () )   ",
    r"    '-./   __    __   \.-'    ",
    r"      |  .####  ####.  |      ",
    r"      | ##(O)#  #(O)## |      ",
    r"      |  '###    ###'  |      ",
    r"       \      ()      /       ",
    r"        '.    --    .'        ",
    r"     .---''-.____.-''---.     ",
    r"    /   /            \   \    ",
    r"====(,,,)============(,,,)====",
    r"     '-'              '-'     ",
)
_PICTURE_WIDTH: Final = 33  # With the space beside it.
_WORDS_START: Final = 2
_WORDS_WIDTH: Final = 30

_STYLES: Final = {"#": "color(94)", "O": "bold bright_yellow", "=": "color(100)"}
_FUR: Final = "color(180)"


def banner(*, model: str, mode: str, folder: str, width: int) -> Text:
    """Return the greeting of a new chat."""
    room = width - _PICTURE_WIDTH
    has_picture = room >= _WORDS_WIDTH
    folder = _end_of(printable(folder), room if has_picture else width)
    words = (
        Text("L O R I S", "bold color(180)"),
        Text("slow, but it holds on", "italic dim"),
        Text(),
        Text(printable(model), "cyan"),
        Text(f"approval mode: {mode}"),
        Text(folder, "dim"),
        Text("/help lists the commands", "dim"),
    )

    if not has_picture:
        return Text("\n").join(words)

    lines: list[Text] = []

    for number, picture_line in enumerate(_PICTURE_LINES):
        line = Text()

        for character in picture_line.ljust(_PICTURE_WIDTH):
            line.append(character, _STYLES.get(character, _FUR))

        if 0 <= number - _WORDS_START < len(words):
            line.append_text(words[number - _WORDS_START])
            line.truncate(width)

        lines.append(line)

    return Text("\n").join(lines)


def _end_of(path: str, width: int) -> str:
    """Return the path, or its end when it is too long."""
    return path if len(path) <= width else f"...{path[3 - width :]}"
