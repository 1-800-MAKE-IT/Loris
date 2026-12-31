"""The safety floor: changes to the computer itself that are refused in every mode.

Contract
--------
- ``change_refusal(path, *, workspace) -> str | None``: why the file at this absolute path may not
  be written; ``None``: it may.
- ``command_refusal(command, *, workspace) -> str | None``: why a command may not run. Refused are:
  - removing, moving, or changing the rights of a protected place, or writing or copying into one;
  - the same for a folder that holds much more than the work: one around the workspace, a top
    folder, the home folder, or a personal folder in it, such as Documents;
  - programs that format disks or change how the computer starts, and changes to the registry.

Protected places are those of the operating system and of installed programs, on Windows, Linux
and macOS, and every drive as such. What is inside the workspace never is, but for a personal
folder when the workspace is the home folder.

It judges what a command acts on, and not the words in it: naming a protected place, in a message
or to read it, is fine.

**This stops accidents, not every case.** A command that hides what it does, in a script or a
variable, is not caught. In the modes that ask, the user sees each command; ``auto`` belongs in a
container.

This module does NOT know the modes or ask anybody (``permissions.py`` and its callers do), or read
the script (``shell_commands.py`` does).
"""

import posixpath
import re
from pathlib import Path
from typing import Final

from loris.conversation.command_targets import targets_of
from loris.conversation.shell_commands import commands_in
from loris.conversation.system_commands import changes_the_system
from loris.workspace import Workspace

# Nothing may be changed in these, or put there.
_SYSTEM: Final = re.compile(
    r"(?:[a-z]:/(?:windows|program files(?: \(x86\))?|programdata|recovery|boot|efi"
    r"|system volume information)"
    r"|/(?:etc|usr|boot|bin|sbin|lib|lib64|dev|proc|sys|system|library|applications))(?:/.*)?"
    r"|[a-z]:/?|/"
)
# These may not be removed as a whole.
_TOP_FOLDER: Final = re.compile(r"(?:[a-z]:)?/(?!tmp$)[^/]+")

# Not places: every script sends its output there.
_STREAMS: Final = re.compile(r"/dev/(?:null|stdin|stdout|stderr|tty|fd/\d)")

# How a path may begin on Windows, and a drive in Git Bash and WSL.
_LONG_PATH: Final = re.compile(r"^//[?.]/|^//(?:localhost|127\.0\.0\.1)/(?=[a-z]\$)", re.I)
_DRIVE: Final = re.compile(r"^(?:/mnt|/cygdrive)?/([a-z])(?=/|$)|^([a-z])\$(?=/|$)", re.I)

_VARIABLE: Final = re.compile(r"%([\w()]+)%|\$\{(?:env:)?([\w()]+)\}|\$(?:env:)?(\w+)", re.I)
_KNOWN_VARIABLES: Final = {
    "systemroot": "c:/windows",
    "windir": "c:/windows",
    "systemdrive": "c:",
    "programfiles": "c:/program files",
    "programfiles(x86)": "c:/program files (x86)",
    "programdata": "c:/programdata",
    "homedrive": "c:",
}

_WHY: Final = (
    "Refused in every mode: {what}. Do not look for another way to do it. If the user needs it, "
    "tell them exactly what to do themselves."
)


def change_refusal(path: str, *, workspace: Workspace) -> str | None:
    """Return why the file at ``path`` may not be written, or ``None``."""
    root = _absolute(workspace.root, folder="/")
    harm = _harm(_absolute(path, folder=root), root, is_changed=False)

    return _WHY.format(what=harm) if harm else None


def command_refusal(command: str, *, workspace: Workspace) -> str | None:
    """Return why ``command`` may not run, or ``None``."""
    root = _absolute(workspace.root, folder="/")

    for part in commands_in(command):
        if changes_the_system(part):
            return _WHY.format(what="it changes a disk, the registry or how the computer starts")

        folder = root

        for change in part.folder_changes:
            folder = _absolute(change, folder=folder)

        targets = targets_of(part)

        for words, is_changed in ((targets.changed, True), (targets.written_into, False)):
            for word in words:
                if what := _harm(_absolute(word, folder=folder), root, is_changed=is_changed):
                    return _WHY.format(what=what)

    return None


def _harm(place: str, root: str, *, is_changed: bool) -> str | None:
    """Return what is wrong with changing ``place``, or writing into it."""
    holds_much = f"it changes {place}, which holds much more than this work"

    # First, because the home folder may be the workspace.
    if is_changed and place in (_home(), *_personal_folders()):
        return holds_much

    # A whole drive as the workspace makes nothing on it free.
    is_inside = place.startswith(f"{root}/") or (place == root and not root.endswith("/"))

    if is_inside or _STREAMS.fullmatch(place):
        return None

    if _SYSTEM.fullmatch(place):
        return f"it changes {place}, which the computer or its programs need"

    is_around = root.startswith(f"{place}/") or _TOP_FOLDER.fullmatch(place)

    return holds_much if is_changed and is_around else None


# ---- Paths, as text: lower case, `/` between the parts, `c:/` for a drive ----


def _absolute(path: str, *, folder: str) -> str:
    """Return ``path``, as it is meant in ``folder``."""

    def value_of(variable: re.Match[str]) -> str:
        name = next(group for group in variable.groups() if group).lower()
        values = {**_KNOWN_VARIABLES, "home": _home(), "userprofile": _home(), "pwd": folder}
        values["homepath"] = _home().removeprefix("c:")

        return values.get(name, variable.group())

    text = _VARIABLE.sub(value_of, path.replace("\\", "/"))
    text = re.sub(r"^~(?=/|$)", lambda _: _home(), text)
    text = _DRIVE.sub(
        lambda drive: f"{drive.group(1) or drive.group(2)}:", _LONG_PATH.sub("", text)
    )

    # Everything in a folder is the folder.
    text = re.sub(r"(?:^|(?<=/))\.?\*(?:\.\*)?/?$", ".", text)
    text = re.sub(r"^([a-z]:)$", r"\1/", text, flags=re.I)

    if not re.match(r"[a-z]:/|/", text, re.I):
        text = f"{folder}/{text}"

    # A second leading slash would survive, and `c:/` has to stay a folder.
    plain = posixpath.normpath(re.sub(r"^/+", "/", text)).lower()

    return f"{plain}/" if re.fullmatch(r"[a-z]:", plain) else plain


def _home() -> str:
    """Return the user's home folder."""
    return Path.home().as_posix().lower()


def _personal_folders() -> tuple[str, ...]:
    """Return the folders in the home folder that hold a person's files and settings."""
    names = "desktop documents downloads pictures music videos onedrive appdata .ssh .config"

    return tuple(f"{_home()}/{name}" for name in names.split())
