"""The commands of an interactive chat: everything the user types that starts with ``/``.

Contract
--------
- ``COMMANDS``: each command, as it is typed, with what it does. ``/help`` shows it, and Tab
  completes the names.
- ``is_command(text) -> bool``: one word that starts with ``/``, then nothing or a space. So a
  message may begin with a path such as ``/etc/hosts``.
- ``SlashCommands(session, *, harness, screen)`` and ``async run(text) -> NextChat | None``.
- ``NextChat``: what the terminal must do next, when it is not to stay in this chat:
  ``OpenChat(record, draft)``, with ``None`` for a new chat, or ``Leave()``. After ``/branch``, the
  draft is the message that the branch starts before.

A wrong command or argument is explained and changes nothing. Library errors propagate.

This module does NOT open chats (``interactive_chat.py`` does).
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from loris.application import Loris
from loris.chats import ChatRecord, ChatSession
from loris.conversation import APPROVAL_MODES
from loris.terminal.interrupts import run_interruptible
from loris.terminal.mode_line import MODE_MEANINGS
from loris.terminal.screen import Screen

COMMANDS: Final[Mapping[str, str]] = {
    "/new": "start a new chat",
    "/chats": "list the chats of this folder; /chats 2 opens the second",
    "/history": "list your messages in this chat; /history 3 shows the third and its reply",
    "/branch": "/branch 3 goes back to your third message, to change it, in a new chat",
    "/trace": "show every step of the last response again",
    "/compact": "shorten the conversation now",
    "/mode": "/mode plan, ask, edits or auto: what needs approval; Shift+Tab changes it too",
    "/status": "model, context size, cost and approval mode",
    "/help": "show this",
    "/exit": "leave; the chat is kept",
}


@dataclass(frozen=True, slots=True)
class OpenChat:
    """Go to another chat; ``None`` is a new one. ``draft`` is put in its input line."""

    record: ChatRecord | None
    draft: str = ""


@dataclass(frozen=True, slots=True)
class Leave:
    """End the program."""


type NextChat = OpenChat | Leave


def is_command(text: str) -> bool:
    """Return whether ``text`` is a command and not a message."""
    return re.match(r"/[a-z]+(\s|$)", text) is not None


class SlashCommands:
    """The commands, for one open chat."""

    def __init__(self, session: ChatSession, *, harness: Loris, screen: Screen) -> None:
        self._session = session
        self._harness = harness
        self._screen = screen

    async def run(self, text: str) -> NextChat | None:
        """Do what ``text`` says."""
        name, _, argument = text.partition(" ")
        argument = argument.strip()

        match name:
            case "/new":
                return OpenChat(None)
            case "/exit":
                return Leave()
            case "/chats":
                return await self._chats(argument)
            case "/branch":
                return await self._branch(argument)
            case "/history":
                await self._history(argument)
            case "/trace":
                if not self._screen.response.show_trace():
                    self._screen.show_note("There is no response yet.")
            case "/compact":
                await self._compact()
            case "/mode":
                self._mode(argument)
            case "/status":
                await self._status()
            case "/help":
                self._screen.show_table(COMMANDS.items())
            case _:
                self._screen.show_note(f"There is no command {name}. /help lists them.")

        return None

    # ---- Commands ----

    async def _chats(self, argument: str) -> NextChat | None:
        """List the chats, or open one."""
        records = await self._harness.chats()
        number = self._number(argument, len(records), "chat")

        if number is not None:
            return OpenChat(records[number - 1])

        if not argument:
            self._screen.show_table(
                (str(position), f"{record.changed_at.astimezone():%d %b %H:%M}", record.title)
                for position, record in enumerate(records, start=1)
            )
        return None

    async def _branch(self, argument: str) -> NextChat | None:
        """Start a chat from an earlier point of this one."""
        turns = await self._session.turns()
        number = self._number(argument, len(turns), "message")

        if number is None:
            if not argument:
                self._screen.show_note(f"{COMMANDS['/branch']}. /history lists them.")
            return None

        record = await self._session.branch(number)
        self._screen.show_note("Files stay as they are: a branch only goes back in the chat.")

        return OpenChat(record, draft=turns[number - 1].text)

    async def _history(self, argument: str) -> None:
        """List the user's messages, or show one with its reply."""
        turns = await self._session.turns()
        number = self._number(argument, len(turns), "message")

        if number is not None:
            self._screen.show_turn(turns[number - 1])
        elif not argument:
            self._screen.show_table(
                (str(turn.number), " ".join(turn.text.split())[:80]) for turn in turns
            )

    async def _compact(self) -> None:
        """Shorten the conversation."""
        response = self._screen.response
        status = await self._session.status()
        limit = self._harness.settings.compact_at_tokens
        response.begin(context_tokens=status.context_tokens, context_limit=limit)

        with response.working():
            response.show_update(await run_interruptible(self._session.compact()))

    def _mode(self, argument: str) -> None:
        """Change what needs approval."""
        if argument in APPROVAL_MODES:
            self._session.approval_mode = argument
            self._screen.show_note(f"Approval mode: {argument}.")
        else:
            self._screen.show_table(MODE_MEANINGS.items())
            self._screen.show_note(f"Now: {self._session.approval_mode}.")

    async def _status(self) -> None:
        """Show where the chat stands."""
        settings = self._harness.settings
        model = settings.main_model.model_identifier
        limit = settings.compact_at_tokens
        status = await self._session.status()

        self._screen.show_table(
            [
                ("Model", f"{model} ({self._harness.provider_name})"),
                ("Context", f"{status.context_tokens:,} tokens; shortened at {limit:,}"),
                ("Cost", f"${status.estimated_cost:.4f} for this chat"),
                ("Mode", self._session.approval_mode),
            ]
        )

    # ---- Arguments ----

    def _number(self, argument: str, highest: int, what: str) -> int | None:
        """Return the number that was typed; say what is wrong with any other argument."""
        if argument.isdecimal() and 1 <= int(argument) <= highest:
            return int(argument)

        if argument or not highest:
            self._screen.show_note(
                f"There is no {what} {argument}; there are {highest}."
                if argument
                else f"There is no {what} yet."
            )

        return None
