r"""Reads a script as the simple commands it runs, without running anything.

Contract
--------
- ``ShellCommand``: a frozen, slotted dataclass:
  - ``program``: its name in lower case, without folder and ``.exe``: ``rm``, ``remove-item``;
  - ``words``: what follows, without quotes, each ``\`` turned into ``/``;
  - ``folder_changes``: the words of every ``cd`` before it, in order;
  - ``written``: the files its output goes to;
  - ``listed``: what the listing command before it in a pipe looked at, as in ``find x | xargs rm``.
- ``names(text) -> frozenset[str]``: the words of a text, for tables of programs.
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
_QUOTED: Final = re.compile(r"\"((?:\\\"|[^\"])*)\"|'([^']*)'")
_ASSIGNMENT: Final = re.compile(r"\w+=")


def names(text: str) -> frozenset[str]:
    """Return the words of ``text``."""
    return frozenset(text.split())


_CHANGES_FOLDER: Final = names("cd chdir pushd set-location sl")
_LISTS_FILES: Final = names("find fd ls dir get-childitem gci get-item")
_RUNS_ELSEWHERE: Final = names("docker podman kubectl ssh wsl")

# They run the command that follows them, or stand in front of one.
_PREFIXES: Final = names("sudo command env time nohup exec xargs npx do then else { !")
_OPTIONS_WITH_VALUE: Final = names("-u -n -I -P -L")  # Of sudo and xargs.

# They run the text after this option.
_RUNS_TEXT: Final = {
    "cmd": re.compile(r"/{1,2}[ck]", re.I),
    "powershell": re.compile(r"-c(?:ommand)?|[^-/].*", re.I),  # Its own default is a command.
    "pwsh": re.compile(r"-c(?:ommand)?", re.I),
    "bash": re.compile(r"-\w*c"),
    "sh": re.compile(r"-\w*c"),
}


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
    folder_changes: tuple[str, ...] = ()
    listed: tuple[str, ...] = ()

    for words, written, is_piped in _statements(script):
        for command in _unwrapped(words):
            if command.program in _CHANGES_FOLDER:
                folder_changes += tuple(w for w in command.words if not _is_option(w))[-1:]
                continue

            commands.append(
                ShellCommand(
                    command.program,
                    command.words,
                    folder_changes + command.folder_changes,
                    written,
                    listed or command.listed,
                )
            )

        if not is_piped:
            listed = ()
        elif commands and commands[-1].program in _LISTS_FILES:
            listed = commands[-1].words

    return commands


def _statements(script: str) -> Iterator[tuple[list[str], tuple[str, ...], bool]]:
    """Yield the words of each statement, its output files, and whether a pipe follows it."""
    words: list[str] = []
    written: list[str] = []
    is_file_next = False
    text = _HERE_DOCUMENT.sub(r"\3", script.replace("\\\n", " "))

    for token in _TOKEN.finditer(f"{text}\n"):
        match token.lastgroup:
            case "word" if is_file_next:
                written.append(_plain(token.group()))
                is_file_next = False
            case "word":
                words.append(token.group())
            case "redirect":
                is_file_next = token.group().endswith(">")
            case "separator":
                if words or written:
                    yield words, tuple(written), token.group() == "|"

                words, written, is_file_next = [], [], False
            case _:
                pass  # A comment.


def _unwrapped(raw_words: Sequence[str]) -> list[ShellCommand]:
    """Return the command that these words run, or the ones inside it."""
    words = list(raw_words)

    while words:
        program = _program_name(words[0])

        if program in _RUNS_ELSEWHERE:
            return []

        if program in _PREFIXES or _ASSIGNMENT.match(words[0]):
            words = words[1:]

            while words and _is_option(words[0]):
                words = words[2:] if words[0] in _OPTIONS_WITH_VALUE else words[1:]

            continue

        if option := _RUNS_TEXT.get(program):
            for position, word in enumerate(words[1:], start=1):
                if option.fullmatch(word):
                    # Without an option before it, this word already is the command's first.
                    inner = words[position + word.startswith(("-", "/")) :]
                    return commands_in(_unquoted(inner[0]) if len(inner) == 1 else " ".join(inner))

        return [ShellCommand(program, tuple(_plain(word) for word in words[1:]))]

    return []


# ---- Words ----


def _is_option(word: str) -> bool:
    """Whether a word is an option in the style of bash or PowerShell."""
    return word.startswith("-")


def _program_name(word: str) -> str:
    """Return the bare name of a program."""
    return _plain(word).rsplit("/", 1)[-1].lower().removesuffix(".exe").removesuffix(".com")


def _unquoted(word: str) -> str:
    """Return the word without its quotes."""
    return _QUOTED.sub(lambda quoted: quoted.group(1) or quoted.group(2) or "", word)


def _plain(word: str) -> str:
    """Return the word without quotes and with one kind of separator."""
    return re.sub(r"(?<!:)\\(?=[\s\"'])", "", _unquoted(word)).replace("\\", "/")
