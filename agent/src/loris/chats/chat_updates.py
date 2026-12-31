"""What a chat reports to whoever shows it.

Contract
--------
Frozen, slotted dataclasses:
- ``ChatUpdate``: what a running turn yields: the ``TextPiece``, ``ToolStarted`` and
  ``ToolFinished`` of ``conversation.progress``, and
  - ``Compacted(context_tokens)``: the conversation was shortened to about this size;
  - ``ApprovalNeeded(requests)``: always the last update; the turn waits for
    ``ChatSession.answer``;
  - ``TurnFinished(estimated_cost, model_calls, context_tokens, context_limit)``: always the last
    update. The first two are of this turn; at the limit the conversation is shortened.
- ``ChatPhase``: ``READY`` for a new message; ``CUT_OFF``: the last turn did not end;
  ``AWAITING_APPROVAL``.
- ``ChatStatus(phase, approval_requests, context_tokens, estimated_cost)``: where a chat stands.
  The cost is of the whole chat.

This module does NOT render anything or run a turn.
"""

from dataclasses import dataclass
from enum import StrEnum

from loris.conversation import ApprovalRequest, TextPiece, ToolFinished, ToolStarted


@dataclass(frozen=True, slots=True)
class Compacted:
    """The conversation was shortened."""

    context_tokens: int


@dataclass(frozen=True, slots=True)
class ApprovalNeeded:
    """The turn waits for the user's decisions."""

    requests: tuple[ApprovalRequest, ...]


@dataclass(frozen=True, slots=True)
class TurnFinished:
    """The model is done, and the user is next."""

    estimated_cost: float
    model_calls: int
    context_tokens: int
    context_limit: int


type ChatUpdate = TextPiece | ToolStarted | ToolFinished | Compacted | ApprovalNeeded | TurnFinished


class ChatPhase(StrEnum):
    """What a chat needs next."""

    READY = "ready"
    CUT_OFF = "cut_off"
    AWAITING_APPROVAL = "awaiting_approval"


@dataclass(frozen=True, slots=True)
class ChatStatus:
    """Where a chat stands."""

    phase: ChatPhase
    approval_requests: tuple[ApprovalRequest, ...]
    context_tokens: int
    estimated_cost: float
