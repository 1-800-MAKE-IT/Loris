"""What a command changes: the paths that a program removes, moves or writes to.

Contract
--------
- ``targets_of(command) -> Targets``: a frozen, slotted dataclass of paths, as the command has them:
  - ``changed``: what is itself removed, moved, given other rights or made equal to another
    folder. For a remover without a path, what the listing command before it in the pipe saw;
  - ``written_into``: where something is put, or single files are removed by a rule.

A program that is not listed is taken to change nothing: the modes that ask show it to the user.
This module does NOT know which places are protected (``protected_places.py`` does).
"""

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Final

from loris.conversation.known_programs import (
    CHANGERS,
    COPIERS,
    DESTINATION,
    INTERPRETERS,
    MIRRORS,
    MOVERS,
    OPTIONS_WITH_VALUE,
    PICKS_ALL,
    PICKS_FILES,
    REMOVED_IN_CODE,
    REMOVERS,
    RIGHTS,
    SLASH_OPTION,
    SLASH_OPTIONS,
    WHOLE_FOLDER,
    WRITERS,
)
from loris.conversation.shell_commands import ShellCommand
from loris.conversation.shell_words import names


@dataclass(frozen=True, slots=True)
class Targets:
    """What a command acts on."""

    changed: tuple[str, ...] = ()
    written_into: tuple[str, ...] = ()


# ---- The question ----


def targets_of(command: ShellCommand) -> Targets:
    """Return the paths that the command changes or writes into."""
    rule = next((rule for programs, rule in _RULES if command.program in programs), None)
    own = rule(command) if rule else Targets()

    return Targets(own.changed, (*own.written_into, *command.written))


# ---- One rule for each kind of program ----


def _removed(command: ShellCommand) -> Targets:
    # `xargs -I {}` puts each listed file in the place of the braces.
    if own := tuple(path for path in _paths(command) if path != "{}"):
        return Targets(changed=own)

    return _picked_in(_without_options(command.listed), command.listed)


def _changed(command: ShellCommand) -> Targets:
    return Targets(changed=_paths(command))


def _given_rights(command: ShellCommand) -> Targets:
    """A folder alone, or all that is in it."""
    paths = _paths(command)
    is_whole = any(WHOLE_FOLDER.fullmatch(word) or word[-1:] == "*" for word in command.words)

    return Targets(changed=paths) if is_whole else Targets(written_into=paths)


def _moved(command: ShellCommand) -> Targets:
    *sources, destination = _paths(command) or (".",)

    return Targets(changed=tuple(sources), written_into=(destination,))


def _written(command: ShellCommand) -> Targets:
    """The file that is named, or else the first word: a second one is the text for it."""
    named = _values_of(DESTINATION.get(command.program), command.words)

    return Targets(written_into=named or _paths(command)[:1])


def _made(command: ShellCommand) -> Targets:
    return Targets(written_into=_paths(command))


def _copied(command: ShellCommand) -> Targets:
    paths = _paths(command)
    named = _values_of(DESTINATION.get(command.program), command.words)
    last = paths[1:2] if command.program == "robocopy" else paths[1:][-1:]
    destination = named or (last if command.program in COPIERS else ())

    if any(MIRRORS.fullmatch(word) for word in command.words):
        return Targets(changed=destination)

    return Targets(written_into=destination)


def _edited(command: ShellCommand) -> Targets:
    if not any(word.startswith(("-i", "--in-place")) for word in command.words):
        return Targets()

    has_named_script = _values_of(OPTIONS_WITH_VALUE["sed"], command.words)
    paths = _paths(command)

    return Targets(written_into=paths if has_named_script else paths[1:])


def _found(command: ShellCommand) -> Targets:
    words = command.words
    first_option = next((i for i, word in enumerate(words) if word[0:1] in "-("), len(words))
    executed = [program for option, program in pairwise(words) if "-exec" in option]

    if "-delete" not in words and REMOVERS.isdisjoint(executed):
        return Targets()

    return _picked_in(words[:first_option] or (".",), words)


def _picked_in(folders: tuple[str, ...], words: Sequence[str]) -> Targets:
    """Everything in the folders, or only the files that a rule of ``find`` picks."""
    rules = _values_of(PICKS_FILES, words)
    picks_files = any(not PICKS_ALL.fullmatch(rule) for rule in rules)

    return Targets(written_into=folders) if picks_files else Targets(changed=folders)


def _cleaned(command: ShellCommand) -> Targets:
    if _paths(command)[:1] != ("clean",):
        return Targets()

    return Targets(changed=_values_of(re.compile("-C"), command.words) or (".",))


def _removed_in_code(command: ShellCommand) -> Targets:
    return Targets(changed=tuple(REMOVED_IN_CODE.findall(" ".join(command.words))))


_RULES: Final[Sequence[tuple[frozenset[str], Callable[[ShellCommand], Targets]]]] = (
    (REMOVERS, _removed),
    (CHANGERS, _changed),
    (RIGHTS, _given_rights),
    (MOVERS, _moved),
    (WRITERS, _written),
    (COPIERS | {*DESTINATION}, _copied),
    (names("tee touch mkdir md"), _made),
    (names("sed"), _edited),
    (names("find"), _found),
    (names("git"), _cleaned),
    (INTERPRETERS, _removed_in_code),
)


# ---- Words ----


def _paths(command: ShellCommand) -> tuple[str, ...]:
    """Return the words that are neither options nor the values of options."""
    with_value = OPTIONS_WITH_VALUE.get(command.program)
    has_slash_options = command.program in SLASH_OPTIONS
    before = ("", *command.words)

    return tuple(
        word
        for option, word in pairwise(before)
        if not word.startswith("-")
        and not (has_slash_options and SLASH_OPTION.fullmatch(word))
        and not (with_value and with_value.fullmatch(option))
    )


def _without_options(words: Sequence[str]) -> tuple[str, ...]:
    """Return the words that do not start with a dash."""
    return tuple(word for word in words if not word.startswith("-"))


def _values_of(option: re.Pattern[str] | None, words: Sequence[str]) -> tuple[str, ...]:
    """Return what ``option`` is set to, as ``--option value`` or ``--option=value``."""
    if option is None:
        return ()

    split = [
        part for word in words for part in (word.split("=", 1) if word[:2] == "--" else [word])
    ]

    return tuple(value for name, value in pairwise(split) if option.fullmatch(name))
