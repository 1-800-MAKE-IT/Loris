"""Chats: every conversation is stored, and can be listed, continued and branched.

Contract
--------
Re-exports, from its modules:
- ``chat_record.py``: ``ChatRecord`` and ``new_chat_record``;
- ``chat_storage.py``: ``ChatStorage`` and ``open_chat_storage``;
- ``chat_session.py``: ``ChatSession``;
- ``turn_limits.py``: ``TurnLimits``;
- ``chat_updates.py``: ``ChatUpdate`` and its members, ``ChatPhase`` and ``ChatStatus``;
- ``chat_history.py``: ``Turn``.

Layer 4 of the coding harness: it imports ``conversation`` and the library. The terminal, the
one-shot command and the benchmark all use a chat through ``ChatSession`` only.

This package does NOT build what a chat works with (``application`` does) or show anything.
"""

from coding_harness.chats.chat_history import Turn
from coding_harness.chats.chat_record import ChatRecord, new_chat_record
from coding_harness.chats.chat_session import ChatSession
from coding_harness.chats.chat_storage import ChatStorage, open_chat_storage
from coding_harness.chats.chat_updates import (
    ApprovalNeeded,
    ChatPhase,
    ChatStatus,
    ChatUpdate,
    Compacted,
    TurnFinished,
)
from coding_harness.chats.turn_limits import TurnLimits

__all__ = [
    "ApprovalNeeded",
    "ChatPhase",
    "ChatRecord",
    "ChatSession",
    "ChatStatus",
    "ChatStorage",
    "ChatUpdate",
    "Compacted",
    "Turn",
    "TurnFinished",
    "TurnLimits",
    "new_chat_record",
    "open_chat_storage",
]
