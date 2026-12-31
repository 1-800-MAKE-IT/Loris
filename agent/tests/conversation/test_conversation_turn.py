"""One turn of a chat, from the user's message to the last reply.

Contract under test (``chat_graph.py``, ``model_node.py``, ``tool_node.py``):
- text, tool starts and results are reported as they happen, and stored in order;
- all the results of one reply reach the model in one message;
- costs and the context size are those of the calls that were made;
- a cut-off or an empty reply is replaced by a note, and the turn goes on;
- a failed call ends the turn and leaves the state as it was, and the turn can go on from there;
- the cap of the budget ends a turn that would go on forever.
"""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any

import pytest

from base_harness.errors import ModelBudgetExceededError, ModelOverloadedError
from base_harness.testing import (
    FakeModelServer,
    ScriptedPolicy,
    SimulatedReply,
    SimulatedResponse,
    max_tokens_reply,
    multi_tool_use_reply,
    overloaded,
    text_reply,
    tool_use_reply,
)
from loris.conversation import (
    TextPiece,
    ToolFinished,
    ToolStarted,
    new_chat_state,
    user_entry,
)

type ChatOpener = Callable[..., AbstractAsyncContextManager[Any]]

USAGE = {"input_tokens": 1_000, "output_tokens": 100}


def first_turn(text: str = "go") -> dict[str, Any]:
    return {**new_chat_state("You are a test."), "entries": [user_entry(text)]}


async def test_a_turn_runs_tools_until_the_model_is_done(
    open_chat: ChatOpener, tmp_path: Path
) -> None:
    (tmp_path / "a.txt").write_text("alpha\n", encoding="utf-8")
    calls = [("read_file", {"path": "a.txt"}), ("read_file", {"path": "missing"})]
    replies: list[SimulatedReply] = [
        multi_tool_use_reply(calls, usage=USAGE),
        text_reply("Done.", usage={**USAGE, "input_tokens": 2_000}),
    ]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        async with open_chat(server) as chat:
            state, progress = await chat.run(first_turn(), chat.config())

    # ---- What was reported, in order ----
    kinds = [type(piece) for piece in progress]
    assert kinds == [ToolStarted, ToolFinished, ToolStarted, ToolFinished, TextPiece]
    assert (progress[1].content, progress[1].is_error) == ("lines 1-1 of 1\nalpha", False)
    assert progress[3].is_error

    # ---- What was stored ----
    origins = [entry["origin"] for entry in state["entries"]]
    assert origins == ["user", "model", "tool", "tool", "model"]
    assert state["context_tokens"] == 2_100
    assert state["estimated_cost"] == pytest.approx((3_000 * 1.0 + 200 * 10.0) / 1e6)

    # ---- What the model got ----
    server.journal.assert_no_failures()
    second_request = server.journal.requests[1]
    assert second_request.system_text == "You are a test."
    assert [message["role"] for message in second_request.messages] == [
        "user",
        "assistant",
        "user",
    ]
    results = second_request.messages[2]["content"]
    assert isinstance(results, list)
    assert len(results) == 2


@pytest.mark.parametrize(
    ("unusable", "note"),
    [
        (max_tokens_reply("I will now", usage=USAGE), "passed the output limit of 77 tokens"),
        (SimulatedResponse(content=(), stop_reason="end_turn", usage=USAGE), "was empty"),
    ],
)
async def test_an_unusable_reply_becomes_a_note_and_the_turn_goes_on(
    open_chat: ChatOpener, unusable: SimulatedResponse, note: str
) -> None:
    with FakeModelServer(ScriptedPolicy([unusable, text_reply("Done.", usage=USAGE)])) as server:
        async with open_chat(server, max_tokens=77) as chat:
            state, _ = await chat.run(first_turn(), chat.config())

    assert [entry["origin"] for entry in state["entries"]] == ["user", "harness", "model"]
    assert note in str(server.journal.requests[1].messages)
    assert state["estimated_cost"] == pytest.approx(2 * (1_000 * 1.0 + 100 * 10.0) / 1e6)


async def test_a_failed_call_keeps_the_message_and_the_turn_can_go_on(
    open_chat: ChatOpener,
) -> None:
    with FakeModelServer(ScriptedPolicy([overloaded(), text_reply("Done.")])) as server:
        async with open_chat(server) as chat:
            with pytest.raises(ModelOverloadedError):
                await chat.run(first_turn(), chat.config())
            state, _ = await chat.run(None, chat.config())

    first_request, second_request = server.journal.requests
    assert first_request.messages == second_request.messages
    assert [entry["origin"] for entry in state["entries"]] == ["user", "model"]


async def test_the_budget_ends_a_turn_that_would_never_end(open_chat: ChatOpener) -> None:
    endless = [tool_use_reply("search_files", {}) for _ in range(5)]

    with FakeModelServer(ScriptedPolicy(endless)) as server:
        async with open_chat(server) as chat:
            with pytest.raises(ModelBudgetExceededError, match="max_model_calls"):
                await chat.run(first_turn(), chat.config(max_model_calls=3))

    assert len(server.journal.requests) == 3


async def test_a_chat_stored_before_a_field_existed_goes_on(open_chat: ChatOpener) -> None:
    old_state = {k: v for k, v in first_turn().items() if k not in ("replies", "review")}

    with FakeModelServer(ScriptedPolicy([text_reply("Done.")])) as server:
        async with open_chat(server) as chat:
            state, _ = await chat.run(old_state, chat.config())

    assert state["replies"] == 1
