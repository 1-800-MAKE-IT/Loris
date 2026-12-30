r"""Tool calls as text a terminal can show safely.

Contract
--------
- ``printable(text) -> str``: ``text`` with every control character but line breaks and tabs, and
  every character that changes the direction of writing, made visible as ``\x1b`` and the like.
  What a model writes must never be able to move the cursor, hide or reorder part of a command
  that is up for approval, or set the terminal's title.
- ``tool_call_line(call) -> str``: the tool's name and what it works on, on one line of at most
  ``_MAXIMUM_CHARACTERS``: ``bash  pytest -q``.
- ``change_lines(tool_name, arguments) -> list[str]``: what an edit changes, as the lines of a
  diff, or the lines of a file that is written. Empty for every other tool.
- ``has_failed(finished) -> bool``: a tool error, or a command that did not exit with 0. The
  latter is a normal result to the model, so only the text says it.

All are pure. This module does NOT print or colour anything.
"""

from collections.abc import Mapping
from difflib import unified_diff
from typing import Final
from unicodedata import bidirectional, category

from base_harness.types import ToolCall
from coding_harness.conversation import ToolFinished

_MAXIMUM_CHARACTERS: Final = 100

# Unicode's names for control characters, broken halves, and line and paragraph separators.
_CONTROL_CATEGORIES: Final = frozenset({"Cc", "Cs", "Zl", "Zp"})
_DIRECTION_CONTROLS: Final = frozenset(
    {"LRE", "RLE", "LRO", "RLO", "PDF", "LRI", "RLI", "FSI", "PDI"}
)

# The argument that says what each tool works on, in order of preference.
_MAIN_ARGUMENTS: Final = (
    "command",
    "path",
    "text_pattern",
    "file_pattern",
    "query",
    "skill_name",
    "task",
)


def printable(text: str) -> str:
    """Return ``text`` with its control characters made visible."""
    return "".join(
        character.encode("unicode_escape").decode("ascii") if _is_control(character) else character
        for character in text.replace("\r\n", "\n")
    )


def _is_control(character: str) -> bool:
    """Whether ``character`` acts on the terminal instead of being shown."""
    return character not in "\n\t" and (
        category(character) in _CONTROL_CATEGORIES
        or bidirectional(character) in _DIRECTION_CONTROLS
    )


def tool_call_line(call: ToolCall) -> str:
    """Return a tool call on one line."""
    arguments = {} if isinstance(call.arguments, str) else call.arguments
    main = next((arguments[name] for name in _MAIN_ARGUMENTS if arguments.get(name)), "")
    line = printable(f"{call.tool_name}  {main}").replace("\n", " ")

    if len(line) <= _MAXIMUM_CHARACTERS:
        return line.rstrip()

    return line[: _MAXIMUM_CHARACTERS - 3] + "..."


def change_lines(tool_name: str, arguments: Mapping[str, object] | str) -> list[str]:
    """Return what an edit changes, line by line."""
    if isinstance(arguments, str):
        return []

    if tool_name == "write_file":
        return [f"+{line}" for line in printable(str(arguments.get("content"))).split("\n")]

    if tool_name != "edit_file":
        return []

    old, new = (
        printable(str(arguments.get(name))).split("\n") for name in ("old_text", "new_text")
    )

    # The first two lines name the files; the position in the file is not known here.
    return [
        line
        for line in list(unified_diff(old, new, lineterm="", n=2))[2:]
        if not line.startswith("@@")
    ]


def has_failed(finished: ToolFinished) -> bool:
    """Return whether the call went wrong, as a person would see it."""
    is_command = finished.call.tool_name == "bash"

    return finished.is_error or (is_command and not finished.content.endswith("[exit code 0]"))
