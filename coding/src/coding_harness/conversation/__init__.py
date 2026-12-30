"""Conversation: the state of one chat, and the graph that runs its turns.

Contract
--------
Re-exports, from its modules:
- ``chat_state.py``: ``ChatState``, ``ChatEntry``, ``ApprovalDecision``, ``new_chat_state``,
  ``user_entry``, ``tool_result_entry``, ``unanswered_calls`` and ``is_turn_over``;
- ``model_view.py``: ``entries_size``;
- ``compaction_node.py``: ``build_compaction_node``, for shortening between turns;
- ``permissions.py``: ``ApprovalMode``, ``ApprovalRequest`` and ``APPROVAL_MODE_KEY``;
- ``tool_node.py``: ``refusal_text``;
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
    is_turn_over,
    new_chat_state,
    tool_result_entry,
    unanswered_calls,
    user_entry,
)
from coding_harness.conversation.compaction_node import build_compaction_node
from coding_harness.conversation.model_view import entries_size
from coding_harness.conversation.permissions import (
    APPROVAL_MODE_KEY,
    ApprovalMode,
    ApprovalRequest,
)
from coding_harness.conversation.progress import TextPiece, ToolFinished, ToolStarted
from coding_harness.conversation.tool_node import refusal_text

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
    "build_compaction_node",
    "entries_size",
    "is_turn_over",
    "new_chat_state",
    "refusal_text",
    "tool_result_entry",
    "unanswered_calls",
    "user_entry",
]
