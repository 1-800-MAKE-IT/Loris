"""The commands about chats: find, open, rename, delete and branch them.

Contract
--------
``ChatCommands(session, *, harness, screen, user_input)``, for one open chat:
- ``choose(argument) -> OpenChat | None``: with a number, opens that chat. Without one, a menu of
  the chats of this folder, last changed first. Enter opens the marked one, ``r`` renames it and
  ``d`` deletes it after a question; the menu then comes back, with the same chat marked;
- ``rename(argument)``: gives the open chat a title;
- ``branch(argument) -> OpenChat | None``: a new chat with all before a message of this one, and
  that message as the draft;
- ``history(argument)``: lists the user's messages, or shows one with its reply.

A wrong argument is explained and changes nothing. Library errors propagate, for example when
another terminal has the chat.

This module does NOT open chats (``interactive_chat.py`` does).
"""

from loris.application import Loris
from loris.chats import ChatRecord, ChatSession
from loris.terminal.command_names import COMMANDS
from loris.terminal.next_step import OpenChat
from loris.terminal.screen import Screen
from loris.terminal.tool_text import printable
from loris.terminal.user_input import UserInput


class ChatCommands:
    """What the user can do with the chats."""

    def __init__(
        self, session: ChatSession, *, harness: Loris, screen: Screen, user_input: UserInput
    ) -> None:
        self._session = session
        self._harness = harness
        self._screen = screen
        self._user_input = user_input

    # ---- All chats ----

    async def choose(self, argument: str) -> OpenChat | None:
        """Open a chat by its number, or show the menu of chats."""
        records = await self._harness.chats()

        if argument or not records:
            number = self._number(argument, len(records), "chat")

            return None if number is None else OpenChat(records[number - 1])

        marked = ""

        while records:
            # A renamed chat moves up, so the mark goes by the chat and not by its place.
            identifiers = [record.chat_identifier for record in records]
            picked = await self._user_input.pick(
                [self._row(number, record) for number, record in enumerate(records, start=1)],
                keys={"r": "rename", "d": "delete"},
                start=identifiers.index(marked) if marked in identifiers else 0,
            )

            if picked is None:
                return None

            record = records[picked.index]
            marked = record.chat_identifier

            if picked.key == "r":
                await self._rename(record)
            elif picked.key == "d":
                await self._delete(record)
            else:
                return OpenChat(record)

            records = await self._harness.chats()

        return None

    def _row(self, number: int, record: ChatRecord) -> str:
        """Return the line of a chat in the menu."""
        changed_at = f"{record.changed_at.astimezone():%d %b %H:%M}"
        here = "  (this chat)" if self._is_open(record) else ""

        return f"{number:>2}  {changed_at}  {printable(record.title)}{here}"

    async def _rename(self, record: ChatRecord) -> None:
        """Ask for a title, and give it to the chat."""
        title = await self._user_input.read_line("New title: ", draft=record.title)

        if not title:
            return

        if self._is_open(record):
            await self._session.rename(title)
        else:
            await self._harness.storage.rename(record.chat_identifier, title)

    async def _delete(self, record: ChatRecord) -> None:
        """Remove the chat if the user is sure."""
        if self._is_open(record):
            self._screen.show_note("This chat is open. Go to another one first: /new.")
            return

        question = f"Delete '{printable(record.title)}' for good? y = yes: "

        if (await self._user_input.read_line(question)).lower() in ("y", "yes"):
            await self._harness.storage.delete(record.chat_identifier)

    def _is_open(self, record: ChatRecord) -> bool:
        """Return whether ``record`` is the chat we are in."""
        return record.chat_identifier == self._session.record.chat_identifier

    # ---- This chat ----

    async def rename(self, argument: str) -> None:
        """Give this chat a title."""
        if argument:
            await self._session.rename(argument)

        title = self._session.record.title
        self._screen.show_note(f"Title: {title}" if title else COMMANDS["/rename"])

    async def branch(self, argument: str) -> OpenChat | None:
        """Start a chat from an earlier point of this one."""
        turns = await self._session.turns()

        if turns and not argument:
            self._screen.show_note(f"{COMMANDS['/branch']}. /history lists them.")
            return None

        number = self._number(argument, len(turns), "message")

        if number is None:
            return None

        record = await self._session.branch(number)
        self._screen.show_note("Files stay as they are: a branch only goes back in the chat.")

        return OpenChat(record, draft=turns[number - 1].text)

    async def history(self, argument: str) -> None:
        """List the user's messages, or show one with its reply."""
        turns = await self._session.turns()

        if turns and not argument:
            self._screen.show_table(
                (str(turn.number), " ".join(turn.text.split())[:80]) for turn in turns
            )
        elif number := self._number(argument, len(turns), "message"):
            self._screen.show_turn(turns[number - 1])

    # ---- Arguments ----

    def _number(self, argument: str, highest: int, what: str) -> int | None:
        """Return the number that was typed, or say what is wrong with it."""
        if argument.isdecimal() and 1 <= int(argument) <= highest:
            return int(argument)

        self._screen.show_note(
            f"There is no {what} {argument}; there are {highest}."
            if highest
            else f"There is no {what} yet."
        )

        return None
