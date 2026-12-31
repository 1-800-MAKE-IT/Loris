r"""The words of a script: without quotes, as names of programs, and as scripts of their own.

Contract
--------
- ``names(text) -> frozenset[str]``: the words of a text, for tables of programs.
- ``is_option(word)``: whether it is an option in the style of bash or PowerShell.
- ``program_name(word)``: the bare name of a program, in lower case.
- ``unquoted(word)``: the word without its quotes. ``plain(word)``: also with ``/`` for each ``\``.
- ``script_of(program, words) -> str``: the script that a shell is given in its arguments, as in
  ``bash -c "..."``; empty for one in a file, and for a program that is no shell.

This module does NOT split a script into commands (``shell_commands.py`` does).
"""

import re
from collections.abc import Sequence
from typing import Final

_QUOTED: Final = re.compile(r"\"((?:\\\"|[^\"])*)\"|'([^']*)'")

# Shells: the option before the script they run, and their options that have a value.
_POWERSHELL: Final = (
    re.compile(r"-c(?:ommand)?", re.I),
    re.compile(r"-(?:ex\w*|ep|w\w*|f(?:ile)?|v\w*|inputformat|outputformat|config\w*)", re.I),
)
_SHELLS: Final = {
    "cmd": (re.compile(r"/{1,2}[ck]", re.I), re.compile("(?!)")),
    "powershell": _POWERSHELL,
    "pwsh": _POWERSHELL,
    "bash": (re.compile(r"-\w*c"), re.compile(r"[-+]\w*o")),
    "sh": (re.compile(r"-\w*c"), re.compile(r"[-+]\w*o")),
}


def names(text: str) -> frozenset[str]:
    """Return the words of ``text``."""
    return frozenset(text.split())


def script_of(program: str, words: Sequence[str]) -> str:
    """Return the script that a shell is given in its arguments, or an empty text."""
    if program not in _SHELLS:
        return ""

    script_option, option_with_value = _SHELLS[program]
    is_powershell = _SHELLS[program] is _POWERSHELL

    while words and not script_option.fullmatch(words[0]):
        if option_with_value.fullmatch(words[0]):
            words = words[2:]
        elif words[0].startswith(("-", "/")):
            words = words[1:]
        elif is_powershell:
            words = ["-c", *words]  # Its script needs no option.
        else:
            return ""  # The name of a file.

    script = words[1:] if is_powershell or program == "cmd" else words[1:2]

    return unquoted(script[0]) if len(script) == 1 else " ".join(script)


def is_option(word: str) -> bool:
    """Whether a word is an option in the style of bash or PowerShell."""
    return word.startswith("-")


def program_name(word: str) -> str:
    """Return the bare name of a program."""
    return plain(word).rsplit("/", 1)[-1].lower().removesuffix(".exe").removesuffix(".com")


def unquoted(word: str) -> str:
    """Return the word without its quotes."""

    def content(quoted: re.Match[str]) -> str:
        return (quoted.group(1) or "").replace('\\"', '"') or quoted.group(2) or ""

    return _QUOTED.sub(content, word)


def plain(word: str) -> str:
    """Return the word without quotes and with one kind of separator."""
    return re.sub(r"(?<!:)\\(?=[\s\"'])", "", unquoted(word)).replace("\\", "/")
