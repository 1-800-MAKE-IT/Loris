"""The safety floor: changes to the computer itself that are refused in every mode.

Contract
--------
- ``change_refusal(path) -> str | None``: why a file at this absolute path, with ``/`` separators,
  may not be written; ``None``: it may.
- ``command_refusal(command, *, workspace) -> str | None``: why a command may not run. Refused are:
  - removing, moving, or changing the rights of anything in a protected folder, or writing to it;
  - removing a folder that contains the workspace: the parent, the home folder, a whole drive;
  - programs that format disks or change how the computer starts, and changes to the registry.

Protected folders are those of the operating system and of installed programs, on Windows, Linux
and macOS, whatever the machine is, and the top folder of every drive.

**This stops accidents, not every case.** A command is judged by its text, so one that hides what
it does, in a script or a variable, is not caught. In the modes that ask, the user sees each
command; ``auto`` belongs in a container.

It errs towards refusing: a harmless command that names both a protected folder and ``rm`` in one
statement is refused as well.

This module does NOT know the modes or ask anybody (``permissions.py`` and its callers do).
"""

import re
from typing import Final

from loris.workspace import Workspace

# ---- Places ----

_FOLDERS: Final = (
    r"(?:[a-z]:/(?:windows|program files(?: \(x86\))?|programdata|recovery|boot|efi"
    r"|system volume information)"
    r"|/(?:etc|usr|boot|bin|sbin|lib|lib64|dev|proc|sys|system|library|applications))"
)
_PROTECTED_PATH: Final = re.compile(rf"{_FOLDERS}(?:/.*)?|[a-z]:/[^/]*|/[^/]*")
_PROTECTED_IN_TEXT: Final = re.compile(rf"(?<![\w./~-]){_FOLDERS}(?![\w-])")

# How a command may spell them; its text is lower case by then.
_SPELLINGS: Final = (
    (re.compile(r"[\"'`]"), ""),
    (re.compile(r"\\+"), "/"),
    # Not places: every script sends its output there.
    (re.compile(r"/dev/(?:null|stdin|stdout|stderr|tty|fd/\d)\b"), ""),
    (re.compile(r"%(?:systemroot|windir)%|\$\{?(?:env:)?(?:systemroot|windir)\}?"), "c:/windows"),
    (re.compile(r"%programfiles%|\$\{?(?:env:)?programfiles\}?"), "c:/program files"),
    (re.compile(r"%systemdrive%|\$\{?(?:env:)?systemdrive\}?"), "c:"),
    (re.compile(r"%userprofile%|\$\{?(?:env:)?(?:home|userprofile)\}?"), "~"),
    (re.compile(r"(?<![\w./~-])/([a-z])(?=/|\s|$)"), r"\1:"),
)

# ---- Actions ----

_REMOVES: Final = re.compile(
    r"(?<![\w./-])(?:rm|rmdir|rd|del|erase|unlink|shred|remove-item|ri)(?:\.exe)?(?![\w./-])|\s-delete\b"
)
_CHANGES: Final = re.compile(
    r"(?<![\w./-])(?:mv|move|move-item|ren|rename|rename-item|chmod|chown|icacls|takeown|attrib"
    r"|truncate|tee|set-content|out-file)(?:\.exe)?(?![\w./-])"
)
_WRITES_INTO: Final = re.compile(rf">{{1,2}}\s*{_FOLDERS}(?![\w-])")
_NEVER: Final = re.compile(
    r"^\s*(?:sudo\s+|cmd(?:\.exe)?\s+/+c\s+)*(?:format(?:\.com)?\s+[a-z]:|diskpart|mkfs|bcdedit"
    r"|bootrec|bootsect|reg(?:\.exe)?\s+(?:add|delete|import|restore)|cipher\s+/w|vssadmin\s+delete"
    r"|clear-disk|format-volume|initialize-disk|remove-partition|dd\s.*\bof=/dev/)"
    r"|\bhk(?:lm|cu|cr|u|ey_\w+):?/.*(?:remove|set|new)-item|(?:remove|set|new)-item\S*\s.*\bhk(?:lm|cu|cr)\b"
)
_STATEMENTS: Final = re.compile(r"&&|\|\||[;&|\n]|\$\(")
_CHANGE_OF_FOLDER: Final = re.compile(r"^\s*(?:cd|pushd|set-location)\s+(.*?)\s*$")

_WHY: Final = (
    "Refused in every mode: {what}. Do not look for another way to do it. If the user needs it, "
    "tell them exactly what to do themselves."
)


# ---- The two rules ----


def change_refusal(path: str) -> str | None:
    """Return why the file at ``path`` may not be written, or ``None``."""
    if _PROTECTED_PATH.fullmatch(path.lower()):
        return _WHY.format(what=f"{path} is in a place that the computer or its programs need")

    return None


def command_refusal(command: str, *, workspace: Workspace) -> str | None:
    """Return why ``command`` may not run, or ``None``."""
    text = command.lower()

    for spelling, plain in _SPELLINGS:
        text = spelling.sub(plain, text)

    is_in_protected_folder = False

    for statement in _STATEMENTS.split(text):
        if _NEVER.search(statement):
            return _WHY.format(what="it changes a disk, the registry or how the computer starts")

        if moved := _CHANGE_OF_FOLDER.match(statement):
            folder = moved.group(1)
            is_in_protected_folder = bool(_PROTECTED_IN_TEXT.match(folder)) or _holds_the_workspace(
                folder, workspace
            )

        names_protected = is_in_protected_folder or _PROTECTED_IN_TEXT.search(statement)
        removes = _REMOVES.search(statement)

        if _WRITES_INTO.search(statement) or (
            names_protected and (removes or _CHANGES.search(statement))
        ):
            return _WHY.format(what="it changes a place that the computer or its programs need")

        if removes and any(_holds_the_workspace(word, workspace) for word in statement.split()):
            return _WHY.format(what="it removes a folder that holds much more than this work")

    return None


def _holds_the_workspace(word: str, workspace: Workspace) -> bool:
    """Whether ``word`` names a folder around the workspace, or a whole drive or home folder."""
    folder = re.sub(r"/?\*+(?:\.\*)?$", "/", word)

    if re.fullmatch(r"~/*|[a-z]:/*|/+", folder):
        return True

    # Only a word that can be a path up or an absolute one is worth resolving.
    if not re.match(r"\.\.|[a-z]:/|/", folder):
        return False

    resolved = workspace.resolve(folder).path.lower().rstrip("/")

    return workspace.root.lower().startswith(f"{resolved}/")
