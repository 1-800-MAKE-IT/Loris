"""Reads the stored entries of a chat: its turns, a repair and a branch. All pure.

Contract
--------
- ``Turn``: a frozen, slotted dataclass ``{number, text, entries}``: what the user typed and
  everything up to their next message. Numbers start at 1.
- ``turns_of(entries) -> tuple[Turn, ...]``.
- ``results_for_interrupted_calls(state, *, had_started) -> list[ChatEntry]``: a result for each
  call that has none, so that the model can be called again. A refused call says so. Otherwise
  the first may have done something when it ``had_started``, and says that. That includes a
  worker that was stopped while it waited for an answer: it may have changed files before. The
  others had not started, because calls run one at a time. No call is ever run a second time by
  the harness.
- ``state_before_turn(state, number) -> ChatState``: the start of a branch: every entry before
  that turn's message, under the same system prompt and allowed commands. The model sees it from
  the last summary before the cut, or from the start. ``ConfigurationError``: no such turn.

This module does NOT touch files: a branch does not undo changes to them.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Final

from base_harness.errors import ConfigurationError
from base_harness.types import text_of_message
from loris.conversation import (
    ChatEntry,
    ChatState,
    entries_size,
    new_chat_state,
    refusal_text,
    tool_result_entry,
    unanswered_calls,
)

_MAY_HAVE_RUN: Final = (
    "Interrupted: this call may have run, partly or fully. Check before repeating it."
)
_DID_NOT_RUN: Final = "The turn was stopped before this call, so it did not run."


@dataclass(frozen=True, slots=True)
class Turn:
    """One message of the user and everything that followed from it."""

    number: int
    text: str
    entries: tuple[ChatEntry, ...]


def turns_of(entries: Sequence[ChatEntry]) -> tuple[Turn, ...]:
    """Return the turns in order."""
    bounds = [*_turn_starts(entries), len(entries)]

    return tuple(
        Turn(number, text_of_message(entries[start]["message"]), tuple(entries[start:end]))
        for number, (start, end) in enumerate(pairwise(bounds), start=1)
    )


def results_for_interrupted_calls(state: ChatState, *, had_started: bool) -> list[ChatEntry]:
    """Return the results that an interrupted turn is missing."""
    results: list[ChatEntry] = []

    for position, call in enumerate(unanswered_calls(state["entries"])):
        decision = state["approvals"].get(call.tool_call_identifier)

        if decision is not None and not decision["approved"]:
            content = refusal_text(decision)
        else:
            content = _MAY_HAVE_RUN if had_started and not position else _DID_NOT_RUN

        results.append(tool_result_entry(call, content, is_error=True))

    return results


def state_before_turn(state: ChatState, number: int) -> ChatState:
    """Return the state of a new chat that holds everything before turn ``number``."""
    starts = _turn_starts(state["entries"])

    if not 1 <= number <= len(starts):
        raise ConfigurationError(f"This chat has no message {number}; it has {len(starts)}.")

    entries = state["entries"][: starts[number - 1]]
    summaries = [index for index, entry in enumerate(entries) if entry["origin"] == "summary"]
    context_start = summaries[-1] if summaries else 0

    return ChatState(
        **{
            **new_chat_state(state["system_prompt"]),
            "entries": entries,
            "context_start": context_start,
            "context_tokens": entries_size(entries[context_start:]),
            "allowed_commands": state["allowed_commands"],
        }
    )


def _turn_starts(entries: Sequence[ChatEntry]) -> list[int]:
    """Return the positions of the user's messages."""
    return [index for index, entry in enumerate(entries) if entry["origin"] == "user"]
