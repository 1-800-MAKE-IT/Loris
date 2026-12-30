"""Conversation: the state of one chat, and the graph that runs its turns.

Contract
--------
Re-exports, from its modules:
- ``chat_state.py``: ``ChatState``, ``ChatEntry``, ``ApprovalDecision``, ``new_chat_state``,
  ``user_entry``, ``tool_result_entry`` and ``unanswered_calls``;
- ``permissions.py``: ``ApprovalMode``, ``ApprovalRequest`` and ``APPROVAL_MODE_KEY``;
- ``progress.py``: ``TextPiece``, ``ToolStarted`` and ``ToolFinished``;
- ``chat_dependencies.py``: ``ChatDependencies``;
- ``chat_graph.py``: ``ChatGraph`` and ``build_chat_graph``.

Layer 3 of the coding harness: it imports ``tools``, ``workspace`` and the library.

This package does NOT keep chats, or repair one that was cut off (``chats`` does).
"""

from coding_harness.conversation.chat_dependencies import ChatDependencies
from coding_harness.conversation.chat_graph import ChatGraph, build_chat_graph
from coding_harness.conversation.chat_state import (
    ApprovalDecision,
    ChatEntry,
    ChatState,
    new_chat_state,
    tool_result_entry,
    unanswered_calls,
    user_entry,
)
from coding_harness.conversation.permissions import (
    APPROVAL_MODE_KEY,
    ApprovalMode,
    ApprovalRequest,
)
from coding_harness.conversation.progress import TextPiece, ToolFinished, ToolStarted

__all__ = [
    "APPROVAL_MODE_KEY",
    "ApprovalDecision",
    "ApprovalMode",
    "ApprovalRequest",
    "ChatDependencies",
    "ChatEntry",
    "ChatGraph",
    "ChatState",
    "TextPiece",
    "ToolFinished",
    "ToolStarted",
    "build_chat_graph",
    "new_chat_state",
    "tool_result_entry",
    "unanswered_calls",
    "user_entry",
]
