"""What a command changes: the paths that a program removes, moves or writes to.

Contract
--------
- ``targets_of(command) -> Targets``: a frozen, slotted dataclass of paths, as the command has them:
  - ``changed``: what is itself removed, moved, given other rights or made equal to another
    folder. For a remover without a path, what the listing command before it in the pipe saw;
  - ``written_into``: where something is put, or single files are removed by a rule.
- ``changes_the_system(command) -> bool``: whether it formats a disk, or changes the registry or how
  the computer starts, whatever it is given.

Options are never paths. A program that is not listed here is taken to change nothing: the
modes that ask show it to the user.

This module does NOT know which places are protected (``protected_places.py`` does).
"""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Final

from loris.conversation.shell_commands import ShellCommand, names


@dataclass(frozen=True, slots=True)
class Targets:
    """What a command acts on."""

    changed: tuple[str, ...] = ()
    written_into: tuple[str, ...] = ()


# ---- Programs ----

_REMOVERS: Final = names("rm rmdir rd del erase unlink shred rimraf remove-item ri clear-content")
_CHANGERS: Final = names(
    "ren rename rename-item rni chmod chown chgrp icacls takeown attrib truncate"
)
_MOVERS: Final = names("mv move move-item mi")
_WRITERS: Final = names("tee set-content add-content out-file new-item")
_COPIERS: Final = names("cp copy copy-item xcopy rsync install ln")
_INTERPRETERS: Final = names("python python3 py node")

# Their options begin with `/`, so such a word is not a path.
_SLASH_OPTION: Final = re.compile(r"/{1,2}[a-z?]+(?::.*)?", re.I)
_SLASH_OPTIONS: Final = names(
    "rmdir rd del erase move ren icacls takeown attrib copy xcopy robocopy"
)
_MIRRORS: Final = re.compile(r"/mir|/purge|--delete(?:-\w+)?", re.I)

# The options that say where the result goes.
_DESTINATION: Final[Mapping[str, re.Pattern[str]]] = {
    "tar": re.compile(r"-C|--directory"),
    "curl": re.compile(r"-o|--output"),
    "wget": re.compile(r"-O|-P"),
    "unzip": re.compile(r"-d"),
    "copy-item": re.compile(r"-destination", re.I),
    "expand-archive": re.compile(r"-destinationpath", re.I),
}

_SYSTEM_PROGRAMS: Final = names(
    "diskpart bcdedit bootrec bootsect clear-disk format-volume initialize-disk remove-partition"
)
_SYSTEM_ARGUMENTS: Final[Mapping[str, re.Pattern[str]]] = {
    "format": re.compile(r"(?:^|\s)[a-z]:(?:\s|$)", re.I),
    "reg": re.compile(r"^(?:add|delete|import|restore)\b", re.I),
    "regedit": re.compile(r"/s\b", re.I),
    "vssadmin": re.compile(r"^delete\b", re.I),
    "cipher": re.compile(r"/w\b", re.I),
    "setx": re.compile(r"/m\b", re.I),
    "dd": re.compile(r"\bof=/dev/(?!null)"),
}
_REGISTRY: Final = re.compile(r"^(?:registry::|hk(?:lm|cu|cr|u|ey_\w+)(?::|/))", re.I)
_REGISTRY_PROGRAMS: Final = (
    _REMOVERS | _CHANGERS | _WRITERS | names("set-itemproperty remove-itemproperty")
)
_REMOVED_IN_CODE: Final = re.compile(r"(?:rmtree|remove|unlink|rmdir)\(\s*r?['\"]([^'\"]+)['\"]")


# ---- The two questions ----


def changes_the_system(command: ShellCommand) -> bool:
    """Return whether the command changes a disk, the registry or how the computer starts."""
    program = command.program
    rule = _SYSTEM_ARGUMENTS.get(program)

    if program in _SYSTEM_PROGRAMS or program.startswith("mkfs"):
        return True

    if program in _REGISTRY_PROGRAMS and any(_REGISTRY.match(word) for word in command.words):
        return True

    return rule is not None and rule.search(" ".join(command.words)) is not None


def targets_of(command: ShellCommand) -> Targets:
    """Return the paths that the command changes or writes into."""
    rule = next((rule for programs, rule in _RULES if command.program in programs), None)
    own = rule(command) if rule else Targets()

    return Targets(own.changed, (*own.written_into, *command.written))


# ---- One rule for each kind of program ----


def _removed(command: ShellCommand) -> Targets:
    return Targets(changed=_paths(command) or _without_options(command.listed))


def _changed(command: ShellCommand) -> Targets:
    return Targets(changed=_paths(command))


def _moved(command: ShellCommand) -> Targets:
    *sources, destination = _paths(command) or (".",)

    return Targets(changed=tuple(sources), written_into=(destination,))


def _written(command: ShellCommand) -> Targets:
    return Targets(written_into=_paths(command))


def _copied(command: ShellCommand) -> Targets:
    option = _DESTINATION.get(command.program)
    named = [value for name, value in pairwise(command.words) if option and option.fullmatch(name)]
    paths = _paths(command)
    last = paths[1:2] if command.program == "robocopy" else paths[-1:]
    destination = tuple(named) or (last if command.program in _COPIERS | {"robocopy"} else ())

    if any(_MIRRORS.fullmatch(word) for word in command.words):
        return Targets(changed=destination)

    return Targets(written_into=destination)


def _edited(command: ShellCommand) -> Targets:
    in_place = any(word.startswith("-i") for word in command.words)

    return Targets(written_into=_paths(command)[-1:] if in_place else ())


def _found(command: ShellCommand) -> Targets:
    words = command.words
    first_option = next((i for i, word in enumerate(words) if word[0:1] in "-("), len(words))
    folders = words[:first_option] or (".",)
    executed = [program for option, program in pairwise(words) if "-exec" in option]

    if "-delete" not in words and _REMOVERS.isdisjoint(executed):
        return Targets()

    picks_files = any(word.endswith(("name", "path", "regex", "time", "size")) for word in words)

    return Targets(written_into=folders) if picks_files else Targets(changed=folders)


def _cleaned(command: ShellCommand) -> Targets:
    folders = [value for option, value in pairwise(command.words) if option == "-C"]

    return Targets(changed=tuple(folders) or (".",)) if "clean" in command.words else Targets()


def _removed_in_code(command: ShellCommand) -> Targets:
    return Targets(changed=tuple(_REMOVED_IN_CODE.findall(" ".join(command.words))))


_RULES: Final[Sequence[tuple[frozenset[str], Callable[[ShellCommand], Targets]]]] = (
    (_REMOVERS, _removed),
    (_CHANGERS, _changed),
    (_MOVERS, _moved),
    (_WRITERS, _written),
    (_COPIERS | {"robocopy", *_DESTINATION}, _copied),
    (names("sed"), _edited),
    (names("find"), _found),
    (names("git"), _cleaned),
    (_INTERPRETERS, _removed_in_code),
)


# ---- Words ----


def _paths(command: ShellCommand) -> tuple[str, ...]:
    """Return the words that are no options."""
    has_slash_options = command.program in _SLASH_OPTIONS

    return tuple(
        word
        for word in _without_options(command.words)
        if not (has_slash_options and _SLASH_OPTION.fullmatch(word))
    )


def _without_options(words: Sequence[str]) -> tuple[str, ...]:
    """Return the words that do not start with a dash."""
    return tuple(word for word in words if not word.startswith("-"))
