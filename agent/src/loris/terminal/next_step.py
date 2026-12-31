"""What the terminal does after a command, when it is not just the next prompt.

Contract
--------
Frozen, slotted dataclasses:
- ``Say(text)``: send ``text`` to the model, as if the user had typed it;
- ``OpenChat(record, draft="", provider=None)``: go to another chat; ``record`` of ``None`` is a
  new one. ``draft`` is put in its input line. With a ``provider``, the program goes on with that
  one;
- ``Leave()``: end the program.
- ``NextChat``: ``OpenChat | Leave``, the two that end the current chat.

This module does NOT do any of it (``terminal_chat.py``, ``interactive_chat.py`` and ``cli.py``
do).
"""

from dataclasses import dataclass

from loris.chats import ChatRecord


@dataclass(frozen=True, slots=True)
class Say:
    """Send this to the model."""

    text: str


@dataclass(frozen=True, slots=True)
class OpenChat:
    """Go to another chat, or on with this one on another provider."""

    record: ChatRecord | None
    draft: str = ""
    provider: str | None = None


@dataclass(frozen=True, slots=True)
class Leave:
    """End the program."""


type NextChat = OpenChat | Leave
