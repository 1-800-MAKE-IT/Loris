"""Conversation: the state of one chat, and the graph that runs its turns.

Contract
--------
Re-exports, from its modules:
- ``chat_state.py``: ``ChatState``, ``ChatEntry``, ``ApprovalDecision``, ``Review``,
  ``new_chat_state``, ``user_entry``, ``tool_result_entry``, ``unanswered_calls`` and
  ``is_turn_over``;
- ``model_view.py``: ``entries_size``;
- ``compaction_node.py``: ``build_compaction_node``, for shortening between turns;
- ``permissions.py``: ``ApprovalRequest``;
- ``run_permissions.py``: ``ApprovalMode``, ``APPROVAL_MODES``, ``RunPermissions`` and
  ``with_permissions``;
- ``tool_node.py``: ``refusal_text``;
- ``review_node.py``: ``Reviewer``;
- ``progress.py``: ``TextPiece``, ``ToolStarted`` and ``ToolFinished``;
- ``chat_dependencies.py``: ``ChatDependencies``;
- ``chat_graph.py``: ``ChatGraph`` and ``build_chat_graph``.

Layer 3 of the coding harness: it imports ``tools``, ``workspace`` and the library.

This package does NOT keep chats, or repair one that was cut off (``chats`` does).
"""

from loris.conversation.chat_dependencies import ChatDependencies
from loris.conversation.chat_graph import ChatGraph, build_chat_graph
from loris.conversation.chat_state import (
    ApprovalDecision,
    ChatEntry,
    ChatState,
    Review,
    is_turn_over,
    new_chat_state,
    tool_result_entry,
    unanswered_calls,
    user_entry,
)
from loris.conversation.compaction_node import build_compaction_node
from loris.conversation.model_view import entries_size
from loris.conversation.permissions import ApprovalRequest
from loris.conversation.progress import TextPiece, ToolFinished, ToolStarted
from loris.conversation.review_node import Reviewer
from loris.conversation.run_permissions import (
    APPROVAL_MODES,
    ApprovalMode,
    RunPermissions,
    with_permissions,
)
from loris.conversation.tool_node import refusal_text

__all__ = [
    "APPROVAL_MODES",
    "ApprovalDecision",
    "ApprovalMode",
    "ApprovalRequest",
    "ChatDependencies",
    "ChatEntry",
    "ChatGraph",
    "ChatState",
    "Review",
    "Reviewer",
    "RunPermissions",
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
    "with_permissions",
]
