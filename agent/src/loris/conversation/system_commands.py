"""Commands that change the computer itself, whatever file they are given.

Contract
--------
``changes_the_system(command) -> bool``: whether it formats or divides a disk, changes the registry
or the settings of every user, or changes how the computer starts.

This module does NOT look at files and folders (``command_targets.py`` does).
"""

import re
from collections.abc import Mapping
from typing import Final

from loris.conversation.shell_commands import ShellCommand
from loris.conversation.shell_words import names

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
_REGISTRY_PROGRAMS: Final = names(
    "remove-item ri rm del rd set-item new-item set-itemproperty new-itemproperty "
    "remove-itemproperty rename-item move-item"
)


def changes_the_system(command: ShellCommand) -> bool:
    """Return whether the command changes a disk, the registry or how the computer starts."""
    program = command.program
    rule = _SYSTEM_ARGUMENTS.get(program)

    if program in _SYSTEM_PROGRAMS or program.startswith("mkfs"):
        return True

    if program in _REGISTRY_PROGRAMS and any(_REGISTRY.match(word) for word in command.words):
        return True

    return rule is not None and rule.search(" ".join(command.words)) is not None
