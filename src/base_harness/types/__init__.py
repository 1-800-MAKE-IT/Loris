"""Shared custom types: identifiers, token usage, conversation messages and tool calls.

Contract
--------
This package re-exports, from its modules:
- ``identifiers.py``: the ``NewType`` identifiers (``ThreadId``, ``AgentName``,
  ``ToolName``, ``ToolCallIdentifier``, ``ModelIdentifier``, ``PromptName``,
  ``SkillName``, ``RunIdentifier``), ``new_thread_id``, ``new_run_identifier``,
  ``validate_tool_name``, ``validate_model_identifier`` and the Pydantic field aliases
  ``AgentNameField``, ``ToolNameField`` and ``ModelIdentifierField``.
- ``usage.py``: ``TokenUsage`` and ``TokenUsageDict``.
- ``messages.py``: the library's own message format: ``ConversationMessage``,
  ``UserMessage``, ``AssistantMessage``, ``NativeReply``, ``TextBlock``, ``ToolCallBlock``,
  ``ToolResultBlock`` and the helpers ``user_text_message``, ``tool_result_block``,
  ``user_tool_results_message`` and ``text_of_message``.
- ``tool_calls.py``: ``ToolDescription``, ``ToolCall`` and ``tool_calls_in_message``.
- ``enumerations.py``: ``EffortLevel``, ``StopReason`` and ``TraceVerbosity`` (their only
  definition).
- ``immutable_mapping.py``: ``ImmutableMapping`` (read-only, hashable, deepcopy- and
  pickle-safe; it imports nothing from ``base_harness``).

This package imports only the standard library, ``pydantic``, ``pydantic_core`` and
``base_harness.errors``. It holds no state and does no I/O.
"""

from base_harness.types.enumerations import EffortLevel, StopReason, TraceVerbosity
from base_harness.types.identifiers import (
    AgentName,
    AgentNameField,
    ModelIdentifier,
    ModelIdentifierField,
    PromptName,
    RunIdentifier,
    SkillName,
    ThreadId,
    ToolCallIdentifier,
    ToolName,
    ToolNameField,
    new_run_identifier,
    new_thread_id,
    validate_model_identifier,
    validate_tool_name,
)
from base_harness.types.immutable_mapping import ImmutableMapping
from base_harness.types.messages import (
    AssistantMessage,
    ConversationMessage,
    NativeReply,
    TextBlock,
    ToolCallBlock,
    ToolResultBlock,
    UserMessage,
    text_of_message,
    tool_result_block,
    user_text_message,
    user_tool_results_message,
)
from base_harness.types.tool_calls import ToolCall, ToolDescription, tool_calls_in_message
from base_harness.types.usage import TokenUsage, TokenUsageDict

__all__ = [
    "AgentName",
    "AgentNameField",
    "AssistantMessage",
    "ConversationMessage",
    "EffortLevel",
    "ImmutableMapping",
    "ModelIdentifier",
    "ModelIdentifierField",
    "NativeReply",
    "PromptName",
    "RunIdentifier",
    "SkillName",
    "StopReason",
    "TextBlock",
    "ThreadId",
    "TokenUsage",
    "TokenUsageDict",
    "ToolCall",
    "ToolCallBlock",
    "ToolCallIdentifier",
    "ToolDescription",
    "ToolName",
    "ToolNameField",
    "ToolResultBlock",
    "TraceVerbosity",
    "UserMessage",
    "new_run_identifier",
    "new_thread_id",
    "text_of_message",
    "tool_calls_in_message",
    "tool_result_block",
    "user_text_message",
    "user_tool_results_message",
    "validate_model_identifier",
    "validate_tool_name",
]
