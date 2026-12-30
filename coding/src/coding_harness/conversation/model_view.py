"""What the model sees of a chat.

Contract
--------
``messages_for_model(state) -> tuple[ConversationMessage, ...]``, pure: the messages of the
entries from ``context_start`` on, with neighbouring user messages joined into one, in order.

Why they are joined: every tool result is stored by its own step, but the vendors want all the
results of one reply in one message. A new user message can also follow a turn that was stopped
before the model replied.

Invariant: the same entries always give the same messages, and adding an entry changes only the
end. The vendors' prompt caches depend on it.

This module does NOT shorten a conversation (``compaction_node.py`` does).
"""

from base_harness.types import ConversationMessage, UserMessage
from coding_harness.conversation.chat_state import ChatState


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
