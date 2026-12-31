"""The state of a chat: everything that was said, and where the turn stands.

Contract
--------
- ``ChatEntry``: ``{origin, message}``: one message and who wrote it. The harness writes user
  messages of its own (``"harness"``), so the role alone does not say what the user typed. A
  ``"summary"`` stands for everything before it.
- ``ApprovalDecision``: ``{approved, feedback}``: the user's answer about one tool call.
- ``Review``: ``{outcome, feedback}``: what a gate said, or that it gave no usable verdict.
- ``ChatState``: the graph's state.
  - ``entries``: complete and append-only. Nothing is ever changed or removed;
  - ``system_prompt``: rendered once, when the chat began, so that the model's cache and its
    preserved reasoning stay valid;
  - ``context_start``: the first entry the model still sees, a summary after a compaction;
  - ``context_tokens``: the size of the last request and its reply;
  - ``approvals``: the decisions about the current reply, by tool call identifier;
  - ``allowed_commands``: the commands the user always allows in this chat. Append-only: while a
    worker runs, several answers can add to it before the step around the worker is saved;
  - ``replies``: how often the model was asked, replies that were discarded included. It
    grows by addition, which also makes it 0 in a chat stored before there was such a field;
  - ``review``: what the gate said about a subagent's work; ``None`` until then, and always for
    the main agent;
  - ``estimated_cost``: of every step of the chat that finished; 0 for a model without prices.
    What a failed step cost counts towards the turn's caps, but not here.
- ``new_chat_state(system_prompt)``; ``user_entry(text)``, ``harness_entry(text)``,
  ``summary_entry(text)`` and ``tool_result_entry(call, content, *, is_error)``: constructors.
- ``unanswered_calls(entries) -> tuple[ToolCall, ...]``: the calls of the last reply that have
  no result yet, in order.
- ``is_turn_over(entries) -> bool``: whether the user is next: nothing was said, or the last entry
  is a reply without unanswered calls. A summary after it changes nothing.

Storage: ``DeltaChannel`` saves only what a step adds. A plain field is saved whole at every
step, so the two long fields use it. Wrapping each message in an entry also keeps LangGraph from
turning it into a LangChain message.

This module does NOT decide what the model sees (``model_view.py``) or run steps.
"""

from collections.abc import Sequence
from operator import add
from typing import Annotated, Literal, TypedDict

from langgraph.channels import DeltaChannel

from base_harness.types import (
    ConversationMessage,
    ToolCall,
    tool_calls_in_message,
    tool_result_block,
    user_text_message,
    user_tool_results_message,
)

# ---- Entries ----


class ChatEntry(TypedDict):
    """One message of a chat, and who wrote it."""

    origin: Literal["user", "model", "tool", "harness", "summary"]
    message: ConversationMessage


class ApprovalDecision(TypedDict):
    """The user's answer about one tool call."""

    approved: bool
    feedback: str


class Review(TypedDict):
    """What a gate said about finished work."""

    outcome: Literal["approved", "rejected", "no_verdict"]
    feedback: str


# ---- Reducers: LangGraph calls them with the current value and the new writes ----


def _append(entries: list[ChatEntry], writes: Sequence[list[ChatEntry]]) -> list[ChatEntry]:
    """Return the entries with every write added."""
    return [*entries, *(entry for write in writes for entry in write)]


def _keep_last(_: str, writes: Sequence[str]) -> str:
    """Return the newest value."""
    return writes[-1]


# ---- State ----


class ChatState(TypedDict):
    """Everything one chat remembers."""

    entries: Annotated[list[ChatEntry], DeltaChannel(_append)]
    system_prompt: Annotated[str, DeltaChannel(_keep_last)]
    context_start: int
    context_tokens: int
    approvals: dict[str, ApprovalDecision]
    allowed_commands: Annotated[list[str], add]
    replies: Annotated[int, add]
    review: Review | None
    estimated_cost: float


def new_chat_state(system_prompt: str) -> ChatState:
    """Return the state of a chat in which nothing was said."""
    return ChatState(
        entries=[],
        system_prompt=system_prompt,
        context_start=0,
        context_tokens=0,
        approvals={},
        allowed_commands=[],
        replies=0,
        review=None,
        estimated_cost=0.0,
    )


# ---- Constructors of entries ----


def user_entry(text: str) -> ChatEntry:
    """Return what the user typed."""
    return ChatEntry(origin="user", message=user_text_message(text))


def harness_entry(text: str) -> ChatEntry:
    """Return a note to the model from the harness itself."""
    return ChatEntry(origin="harness", message=user_text_message(text))


def summary_entry(text: str) -> ChatEntry:
    """Return the message that replaces everything before it."""
    return ChatEntry(origin="summary", message=user_text_message(text))


def tool_result_entry(call: ToolCall, content: str, *, is_error: bool) -> ChatEntry:
    """Return the result of ``call``."""
    block = tool_result_block(call.tool_call_identifier, content, is_error=is_error)

    return ChatEntry(origin="tool", message=user_tool_results_message([block]))


# ---- Readers ----


def unanswered_calls(entries: Sequence[ChatEntry]) -> tuple[ToolCall, ...]:
    """Return the calls of the last reply that have no result yet."""
    answered: set[str] = set()

    for entry in reversed(entries):
        if entry["origin"] == "model":
            calls = tool_calls_in_message(entry["message"])
            return tuple(call for call in calls if call.tool_call_identifier not in answered)

        for block in entry["message"]["content"]:
            if block["type"] == "tool_result":
                answered.add(block["tool_call_identifier"])

    return ()


def is_turn_over(entries: Sequence[ChatEntry]) -> bool:
    """Whether the user is next."""
    origins = [entry["origin"] for entry in entries[-2:]]
    ends_with_reply = origins[-1:] == ["model"] or origins == ["model", "summary"]

    return not entries or (ends_with_reply and not unanswered_calls(entries))
