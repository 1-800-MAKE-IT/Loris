"""The one message that stands for a shortened conversation.

Contract
--------
``compacted_text(entries, summary) -> str``, pure: what the user typed, word for word, and then
the model's summary of everything else.
- The user's messages come from the entries, not from the model, so no compaction can change or
  lose a requirement. All of them are looked at, however often the chat was shortened.
- Together they may have ``MAXIMUM_USER_CHARACTERS``. The first and the newest are always kept;
  then the others, newest first, while they fit. A line says how many were left out. A message
  is kept whole or not at all, so a long specification is never cut in the middle.
- ``require_room_for_user_messages(entries)``: ``ModelContextWindowExceededError`` when the first
  and the newest message alone are too long. Called before the model is paid for a summary.

This module does NOT call the model or change the state (``compaction_node.py``).
"""

from collections.abc import Sequence
from typing import Final

from base_harness.errors import ModelContextWindowExceededError
from base_harness.types import text_of_message
from coding_harness.conversation.chat_state import ChatEntry

MAXIMUM_USER_CHARACTERS: Final = 80_000

_TEMPLATE: Final = """\
This conversation was shortened. These are the user's messages so far, word for word:

{user_messages}

This is your own summary of the rest:

<summary>
{summary}
</summary>

Go on from there."""


def require_room_for_user_messages(entries: Sequence[ChatEntry]) -> None:
    """Check that the messages that are always kept fit."""
    texts = _user_texts(entries)

    if sum(len(texts[position]) for position in _always_kept(texts)) > MAXIMUM_USER_CHARACTERS:
        raise ModelContextWindowExceededError(
            "The conversation is too long, and your messages are too long to shorten it.",
            hint="Start a new chat, and put long text in a file for the model to read.",
        )


def compacted_text(entries: Sequence[ChatEntry], summary: str) -> str:
    """Return the message that replaces the conversation."""
    texts = _user_texts(entries)
    kept = _always_kept(texts)
    size = sum(len(texts[position]) for position in kept)

    # ---- 1. The other messages, newest first, while they fit ----
    for position in reversed(range(len(texts))):
        if position in kept:
            continue

        size += len(texts[position])

        if size > MAXIMUM_USER_CHARACTERS:
            break

        kept.add(position)

    # ---- 2. All of them in the order they were typed ----
    parts = [f"<message>\n{texts[position]}\n</message>" for position in sorted(kept)]
    left_out = len(texts) - len(kept)

    if left_out:
        parts.insert(1, f"[{left_out} of the user's messages left out here]")

    return _TEMPLATE.format(user_messages="\n".join(parts), summary=summary)


def _user_texts(entries: Sequence[ChatEntry]) -> list[str]:
    """Return everything the user typed, in order."""
    return [text_of_message(entry["message"]) for entry in entries if entry["origin"] == "user"]


def _always_kept(texts: Sequence[str]) -> set[int]:
    """Return the positions of the first and the newest message."""
    return {0, len(texts) - 1} if texts else set()
