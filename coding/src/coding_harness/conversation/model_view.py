"""What the model sees of a chat, and how large that is.

Contract
--------
- ``messages_for_model(state) -> tuple[ConversationMessage, ...]``, pure: the messages of the
  entries from ``context_start`` on, with neighbouring user messages joined into one, in order.
- ``context_size(state) -> int``: the tokens of the next request, estimated: those that the last
  call reported, plus the entries added since.
- ``entries_size(entries) -> int``: the estimated tokens of some entries. A model's hidden
  reasoning is not in them, so it is not counted.
- ``estimated_tokens(text) -> int``: a quarter of its characters, the usual rule of thumb.

Why they are joined: every tool result is stored by its own step, but the vendors want all the
results of one reply in one message. A new user message can also follow a turn that was stopped
before the model replied.

Invariant: the same entries always give the same messages, and adding an entry changes only the
end. The vendors' prompt caches depend on it.

This module does NOT shorten a conversation (``compaction_node.py`` does).
"""

import json
from collections.abc import Iterable
from itertools import takewhile

from base_harness.types import ConversationMessage, UserMessage
from coding_harness.conversation.chat_state import ChatEntry, ChatState


def messages_for_model(state: ChatState) -> tuple[ConversationMessage, ...]:
    """Return the conversation as the model gets it."""
    messages: list[ConversationMessage] = []

    for entry in state["entries"][state["context_start"] :]:
        message = entry["message"]
        previous = messages[-1] if messages else None

        if message["role"] == "user" and previous is not None and previous["role"] == "user":
            joined = [*previous["content"], *message["content"]]
            messages[-1] = UserMessage(role="user", content=joined)
        else:
            messages.append(message)

    return tuple(messages)


def context_size(state: ChatState) -> int:
    """Return the estimated size of the next request in tokens."""
    counted_origins = ("model", "summary")
    new_entries = takewhile(
        lambda entry: entry["origin"] not in counted_origins, reversed(state["entries"])
    )

    return state["context_tokens"] + entries_size(new_entries)


def entries_size(entries: Iterable[ChatEntry]) -> int:
    """Return about how many tokens ``entries`` are to the model."""
    contents = [entry["message"]["content"] for entry in entries]

    return estimated_tokens(json.dumps(contents, ensure_ascii=False)) if contents else 0


def estimated_tokens(text: str) -> int:
    """Return about how many tokens ``text`` is."""
    return len(text) // 4
