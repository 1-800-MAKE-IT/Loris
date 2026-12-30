r"""Tool calls as text a terminal can show safely.

Contract
--------
- ``printable(text) -> str``: ``text`` with every control character but line breaks and tabs made
  visible as ``\x1b`` and the like. What a model writes must never be able to move the cursor,
  hide part of a command that is up for approval, or set the terminal's title.
- ``tool_call_line(call) -> str``: the tool's name and what it works on, on one line of at most
  ``_MAXIMUM_CHARACTERS``: ``bash  pytest -q``.

Both are pure. This module does NOT print or colour anything.
"""

from typing import Final

from base_harness.types import ToolCall

_MAXIMUM_CHARACTERS: Final = 100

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
        character
        if character.isprintable() or character in "\n\t"
        else character.encode("unicode_escape").decode("ascii")
        for character in text
    )


def tool_call_line(call: ToolCall) -> str:
    """Return a tool call on one line."""
    arguments = {} if isinstance(call.arguments, str) else call.arguments
    main = next((arguments[name] for name in _MAIN_ARGUMENTS if arguments.get(name)), "")
    line = printable(f"{call.tool_name}  {main}").replace("\n", " ")

    if len(line) <= _MAXIMUM_CHARACTERS:
        return line.rstrip()

    return line[: _MAXIMUM_CHARACTERS - 3] + "..."
