"""What a running turn reports while it works, for a screen to show.

Contract
--------
Frozen, slotted dataclasses, written to LangGraph's custom stream in the order things happen:
- ``TextPiece(text)``: a piece of the reply the model is writing;
- ``ToolStarted(call: ToolCall)``: a tool call that is about to run;
- ``ToolFinished(call, content, is_error, duration_seconds)``: its result, as the model gets it.
  A refused call has one too, without a start.

They are for display only and are never stored. The stored entries are the truth: a reply that
was cut off leaves pieces here and no entry.

This module does NOT render anything (``terminal`` does).
"""

from dataclasses import dataclass

from base_harness.types import ToolCall


@dataclass(frozen=True, slots=True)
class TextPiece:
    """A piece of the reply being written."""

    text: str


@dataclass(frozen=True, slots=True)
class ToolStarted:
    """A tool call that is about to run."""

    call: ToolCall


@dataclass(frozen=True, slots=True)
class ToolFinished:
    """The result of a tool call."""

    call: ToolCall
    content: str
    is_error: bool
    duration_seconds: float
