"""``ChatOptions``: what the user can change while they chat.

Contract
--------
A slotted dataclass that is NOT frozen: whoever holds it may change it at any time, and the next
step of the chat goes by the new value. The terminal gives the same object to every chat that it
opens, so a choice stays when the user goes to another chat.
- ``approval_mode: ApprovalMode``: what needs approval;
- ``compact_at_tokens: int | None``: the size at which a conversation is shortened by itself, or
  ``None`` for never.

This module does NOT hold defaults: they are in the settings file.
"""

from dataclasses import dataclass

from loris.conversation import ApprovalMode


@dataclass(slots=True)
class ChatOptions:
    """The choices of the user, for every chat of this run of the program."""

    approval_mode: ApprovalMode
    compact_at_tokens: int | None
