"""The names of the commands: everything the user can type that starts with ``/``.

Contract
--------
- ``COMMANDS``: each command with what it does, in the order of ``/help``.
- ``ALIASES``: other names, for people who know them from another tool, each with its command.
- ``parse_command(text) -> tuple[str, str] | None``: the command, an alias already replaced, and
  its argument. ``None`` when ``text`` is a message: a command is one word of letters after the
  ``/``, then nothing or a space, so a message may begin with a path such as ``/etc/hosts``.
- ``help_rows()``: the rows of ``/help``.

This module does NOT run commands (``slash_commands.py`` does).
"""

import re
from collections.abc import Iterator, Mapping
from typing import Final

COMMANDS: Final[Mapping[str, str]] = {
    "/new": "start a new chat; this one is kept",
    "/chats": "open, rename or delete a chat of this folder; /chats 2 opens the second",
    "/rename": "/rename TITLE gives this chat a title",
    "/history": "list your messages in this chat; /history 3 shows the third and its reply",
    "/branch": "/branch 3 goes back to your third message, to change it, in a new chat",
    "/model": "go on with another model, local or not; /model local",
    "/mode": "what needs approval: plan, ask, edits or auto; Shift+Tab changes it too",
    "/compact": "shorten the conversation now; /compact auto on, off or 60000 sets when it does so",
    "/status": "model, context, cost and approval mode",
    "/trace": "show every step of the last response again",
    "/init": "have an AGENTS.md written, which every new chat here reads",
    "/help": "show this",
    "/exit": "leave; the chat is kept",
}

ALIASES: Final[Mapping[str, str]] = {
    "/clear": "/new",
    "/resume": "/chats",
    "/rewind": "/branch",
    "/permissions": "/mode",
    "/context": "/status",
    "/cost": "/status",
    "/quit": "/exit",
}


def parse_command(text: str) -> tuple[str, str] | None:
    """Return the command in ``text`` and its argument."""
    if not re.match(r"/[a-z]+(\s|$)", text):
        return None

    name, *rest = text.split(maxsplit=1)

    return ALIASES.get(name, name), " ".join(rest).strip()


def help_rows() -> Iterator[tuple[str, str, str]]:
    """Return each command, its other names and what it does."""
    for name, meaning in COMMANDS.items():
        others = [alias for alias, command in ALIASES.items() if command == name]

        yield name, " ".join(others), meaning
