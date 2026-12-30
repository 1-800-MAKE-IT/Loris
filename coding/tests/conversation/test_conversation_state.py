"""The pure parts of a chat: what the model sees, and which calls have no result.

Contract under test (``chat_state.py``, ``model_view.py``):
- neighbouring user messages reach the model as one, in order, and replies pass unchanged, the
  provider's own form included;
- entries before ``context_start`` are left out;
- joining never changes a stored entry;
- only the last reply's calls can be unanswered, whatever order the results came in.
"""

from copy import deepcopy

from base_harness.types import AssistantMessage, ToolCall, ToolCallIdentifier, ToolName
from coding_harness.conversation import (
    ChatEntry,
    new_chat_state,
    tool_result_entry,
    unanswered_calls,
    user_entry,
)
from coding_harness.conversation.model_view import messages_for_model


def call(identifier: str) -> ToolCall:
    return ToolCall(ToolCallIdentifier(identifier), ToolName("bash"), {"command": identifier})


def reply(*identifiers: str) -> ChatEntry:
    message: AssistantMessage = {
        "role": "assistant",
        "content": [
            {
                "type": "tool_call",
                "tool_call_identifier": ToolCallIdentifier(identifier),
                "tool_name": ToolName("bash"),
                "arguments": {"command": identifier},
            }
            for identifier in identifiers
        ],
        "native_reply": {"provider_name": "p", "content": [{"signature": "s"}]},
    }
    return ChatEntry(origin="model", message=message)


def test_the_model_sees_joined_user_messages_and_untouched_replies() -> None:
    state = new_chat_state("prompt")
    state["entries"] = [
        user_entry("forgotten"),
        user_entry("first"),
        reply("a", "b"),
        tool_result_entry(call("a"), "A", is_error=False),
        tool_result_entry(call("b"), "B", is_error=True),
        user_entry("next"),
    ]
    state["context_start"] = 1
    before = deepcopy(state)

    first, answer, results = messages_for_model(state)

    assert first == user_entry("first")["message"]
    assert answer is state["entries"][2]["message"]
    assert results["role"] == "user"
    assert [block.get("content", block.get("text")) for block in results["content"]] == [
        "A",
        "B",
        "next",
    ]
    assert state == before


def test_only_the_last_reply_can_have_unanswered_calls() -> None:
    old = [user_entry("go"), reply("lost")]
    entries = [*old, reply("a", "b", "c"), tool_result_entry(call("b"), "B", is_error=False)]

    assert unanswered_calls(entries) == (call("a"), call("c"))
    assert unanswered_calls([*entries, user_entry("next")]) == (call("a"), call("c"))
    assert unanswered_calls([user_entry("go")]) == ()
