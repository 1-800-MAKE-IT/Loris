r"""Reads a script as the simple commands it runs, without running anything.

Contract
--------
- ``ShellCommand``: a frozen, slotted dataclass:
  - ``program``: its name in lower case, without folder and ``.exe``: ``rm``, ``remove-item``;
  - ``words``: what follows, without quotes, each ``\`` turned into ``/``;
  - ``folder_changes``: the words of every ``cd`` that holds for it, in order;
  - ``written``: the files its output goes to;
  - ``listed``: what the listing command before it in a pipe looked at, as in ``find x | xargs rm``.
- ``commands_in(script) -> list[ShellCommand]``. It understands what models really write for bash,
  ``cmd`` and PowerShell: quotes, comments, here-documents, pipes, ``cd``, and commands inside
  others, such as ``sudo``, ``cmd /c "..."``, ``powershell -c "..."`` and ``xargs``.

Left out are commands that run on another system: ``docker``, ``ssh``, ``wsl``.

It is no complete shell parser. A command that a variable or another script hides is not seen.

This module does NOT resolve paths or judge anything (``protected_places.py`` does).
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Final

from loris.conversation.folder_track import FolderTrack
from loris.conversation.shell_words import (
    is_option,
    names,
    plain,
    program_name,
    script_of,
)

_HERE_DOCUMENT: Final = re.compile(r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n.*?^\s*\2\s*$", re.S | re.M)
_TOKEN: Final = re.compile(
    r"""
    (?P<comment> (?<!\S)\#[^\n]* )
    | (?P<redirect> [\d&]?>{1,2}(?:&\d)? | <+ )
    | (?P<separator> && | \|\|? | [;&\n()`] )
    | (?P<word> (?: "(?:\\"|[^"])*" | '[^']*' | (?<!:)\\[ \t"'] | [^\s;&|()<>"'`] )+ )
    """,
    re.VERBOSE,
)
_ASSIGNMENT: Final = re.compile(r"\w+=")


_LISTS_FILES: Final = names("find fd ls dir get-childitem gci get-item")
_RUNS_ELSEWHERE: Final = names("docker podman kubectl ssh wsl")

# They run the command that follows them, or stand in front of one.
_PREFIXES: Final = names(
    "sudo command env time timeout nice nohup exec xargs npx if elif while until do then else { !"
)
_OPTIONS_WITH_VALUE: Final = names("-u -n -I -P -L -k")  # Of sudo, xargs, nice and timeout.


@dataclass(frozen=True, slots=True)
class ShellCommand:
    """One program with what it is given."""

    program: str
    words: tuple[str, ...]
    folder_changes: tuple[str, ...] = ()
    written: tuple[str, ...] = ()
    listed: tuple[str, ...] = ()


def commands_in(script: str) -> list[ShellCommand]:
    """Return the commands that ``script`` runs, in order."""
    commands: list[ShellCommand] = []
    folder = FolderTrack()
    listed: tuple[str, ...] = ()

    for words, written, separator in _statements(script):
        for command in _unwrapped(words):
            if folder.follow(command.program, command.words):
                continue

            commands.append(
                ShellCommand(
                    command.program,
                    command.words,
                    folder.changes + command.folder_changes,
                    command.written + written,
                    listed or command.listed,
                )
            )

        if separator == "(":
            folder.enter_subshell()
        elif separator == ")":
            folder.leave_subshell()

        if separator != "|":
            listed = ()
        elif commands and commands[-1].program in _LISTS_FILES:
            listed = commands[-1].words

    return commands


def _statements(script: str) -> Iterator[tuple[list[str], tuple[str, ...], str]]:
    """Yield the words of each statement, its output files, and the separator that ends it."""
    words: list[str] = []
    written: list[str] = []
    is_file_next = False
    text = _HERE_DOCUMENT.sub(r"\3", script.replace("\\\n", " "))

    for token in _TOKEN.finditer(f"{text}\n"):
        match token.lastgroup:
            case "word" if is_file_next:
                written.append(plain(token.group()))
                is_file_next = False
            case "word":
                words.append(token.group())
            case "redirect":
                is_file_next = token.group().endswith(">")
            case "separator":
                yield words, tuple(written), token.group()
                words, written, is_file_next = [], [], False
            case _:
                pass  # A comment.


def _unwrapped(raw_words: Sequence[str]) -> list[ShellCommand]:
    """Return the command that these words run, or the ones inside it."""
    words = list(raw_words)

    while words:
        program = program_name(words[0])

        if program in _RUNS_ELSEWHERE:
            return []

        if program in _PREFIXES or _ASSIGNMENT.match(words[0]):
            words = words[1:]

            while words and is_option(words[0]):
                words = words[2:] if words[0] in _OPTIONS_WITH_VALUE else words[1:]

            words = words[1:] if program == "timeout" else words  # How long.
            continue

        if script := script_of(program, words[1:]):
            return commands_in(script)

        return [ShellCommand(program, tuple(plain(word) for word in words[1:]))]

    return []
