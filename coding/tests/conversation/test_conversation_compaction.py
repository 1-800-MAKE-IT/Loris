"""Shortening a conversation, in the middle of a turn and between turns.

Contract under test (``compaction_node.py``, ``compacted_context.py``, the rule in
``chat_graph.py``):
- over the limit, the model writes a summary, with the prompt, tools and messages it had, and the
  turn goes on from one message; every entry stays stored;
- the user's messages are kept by code, word for word: the first, the newest, then what fits;
- after a compaction the model is always called next, even if the conversation is still too long;
- a useless summary is asked for once more, then the turn fails with nothing changed;
- when the user's own messages are too long, no model call is paid for.
"""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

import pytest

from base_harness.errors import ModelContextWindowExceededError, ModelResponseInvalidError
from base_harness.testing import (
    FakeModelServer,
    ScriptedPolicy,
    max_tokens_reply,
    text_reply,
    tool_use_reply,
)
from coding_harness.conversation import new_chat_state, user_entry
from coding_harness.conversation.compacted_context import compacted_text

type ChatOpener = Callable[..., AbstractAsyncContextManager[Any]]

LARGE = {"input_tokens": 900, "output_tokens": 200}
SMALL = {"input_tokens": 100, "output_tokens": 10}


def first_turn(text: str = "Do {this} exactly.") -> dict[str, Any]:
    return {**new_chat_state("prompt"), "entries": [user_entry(text)]}


def text_of(message: Any) -> str:
    """Return the text blocks of a message as it crossed the wire."""
    return "".join(block.get("text", "") for block in message["content"])


async def test_a_long_turn_is_shortened_and_goes_on(open_chat: ChatOpener) -> None:
    replies = [
        tool_use_reply("search_files", {}, usage=LARGE),
        tool_use_reply("search_files", {}, usage=LARGE),  # Not a summary: asked for once more.
        text_reply("I searched.", usage=LARGE),
        text_reply("Done.", usage=SMALL),
    ]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        async with open_chat(server, compact_at_tokens=1_000) as chat:
            state, _ = await chat.run(first_turn(), chat.config())

    server.journal.assert_no_failures()
    first, summary, _, last = server.journal.requests

    # ---- The summary was asked for on top of the same conversation ----
    assert text_of(summary.messages[0]) == text_of(first.messages[0])
    assert [message["role"] for message in summary.messages] == ["user", "assistant", "user"]
    assert (summary.system_text, summary.body["tools"]) == (first.system_text, first.body["tools"])
    assert "Summarise." in text_of(summary.messages[-1])

    # ---- The model went on from one message, and nothing stored was lost ----
    [only_message] = last.messages
    assert "<message>\nDo {this} exactly.\n</message>" in text_of(only_message)
    assert "<summary>\nI searched.\n</summary>" in text_of(only_message)
    origins = [entry["origin"] for entry in state["entries"]]
    assert origins == ["user", "model", "tool", "summary", "model"]
    assert (state["context_start"], state["context_tokens"]) == (3, 110)
    assert state["estimated_cost"] == pytest.approx((2_800 * 1.0 + 610 * 10.0) / 1e6)


async def test_the_model_always_runs_after_a_compaction(open_chat: ChatOpener) -> None:
    replies = [text_reply("Summary."), text_reply("Done.")]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        async with open_chat(server, compact_at_tokens=1) as chat:
            state, _ = await chat.run(first_turn(), chat.config())

    assert [entry["origin"] for entry in state["entries"]] == ["user", "summary", "model"]


async def test_a_summary_after_a_finished_turn_starts_nothing(open_chat: ChatOpener) -> None:
    replies = [text_reply("Done."), text_reply("Summary."), text_reply("More.")]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        async with open_chat(server) as chat:
            config = chat.config()
            state, _ = await chat.run(first_turn(), config)
            update = await chat.graph.nodes["compact"].bound.ainvoke(state, config)
            await chat.graph.aupdate_state(config, update, as_node="compact")
            assert (await chat.graph.aget_state(config)).next == ()
            await chat.run({"entries": [user_entry("And this.")]}, config)

    [only_message] = server.journal.requests[2].messages
    assert "Summary." in text_of(only_message)
    assert "And this." in text_of(only_message)


async def test_without_a_summary_nothing_changes(open_chat: ChatOpener) -> None:
    replies = [max_tokens_reply("I was"), tool_use_reply("bash", {"command": "ls"})]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        async with open_chat(server, compact_at_tokens=1) as chat:
            config = chat.config()
            with pytest.raises(ModelResponseInvalidError, match="gave no summary"):
                await chat.run(first_turn(), config)
            state = (await chat.graph.aget_state(config)).values

    assert [entry["origin"] for entry in state["entries"]] == ["user"]


async def test_user_messages_that_are_too_long_cost_nothing(open_chat: ChatOpener) -> None:
    with FakeModelServer(ScriptedPolicy([])) as server:
        async with open_chat(server, compact_at_tokens=1) as chat:
            with pytest.raises(ModelContextWindowExceededError, match="too long to shorten"):
                await chat.run(first_turn("x" * 80_001), chat.config())

    assert server.journal.requests == ()


def test_the_first_and_the_newest_messages_come_before_the_others() -> None:
    texts = ["first " + "a" * 30_000, "older " + "b" * 30_000, "newer " + "c" * 30_000, "newest"]

    text = compacted_text([user_entry(text) for text in texts], "S")

    positions = [text.find(part) for part in ("first a", "[1 of the", "newer c", "newest\n")]
    assert positions == sorted(positions)
    assert -1 not in positions
    assert "older" not in text
