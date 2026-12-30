"""A stored chat: turns, restarts, approvals, interruptions, shortening and branches.

Contract under test (``chat_session.py``, ``chat_thread.py``, ``chat_history.py``):
- a chat goes on after a restart with the same messages, reasoning and system prompt;
- a question that waited is asked again after a restart, and the answer runs the call once;
- one turn has one budget, however many approvals it takes;
- a cancelled command is killed; its call gets a result, and the chat goes on;
- a new message instead of an answer withdraws the question;
- a branch holds what came before a message and leaves the original as it was;
- shortening between turns starts nothing.
"""

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any

import pytest

from base_harness.errors import ConfigurationError, ModelBudgetExceededError
from base_harness.testing import (
    FakeModelServer,
    ScriptedPolicy,
    SimulatedResponse,
    multi_tool_use_reply,
    text_reply,
    tool_use_reply,
)
from coding_harness.chats import ApprovalNeeded, ChatPhase, ChatUpdate, TurnFinished

type SessionOpener = Callable[..., AbstractAsyncContextManager[Any]]

USAGE = {"input_tokens": 1_000, "output_tokens": 100}
YES = {"approved": True, "feedback": ""}


async def last(updates: AsyncIterator[ChatUpdate]) -> ChatUpdate:
    return [update async for update in updates][-1]


def approval_of(update: ChatUpdate) -> dict[str, Any]:
    assert isinstance(update, ApprovalNeeded)
    return {request["tool_call_identifier"]: YES for request in update.requests}


def texts(request: Any) -> list[str]:
    """Return every text and tool result of a request, in order."""
    blocks = [block for message in request.messages for block in message["content"]]
    return [str(block.get("text") or block.get("content")) for block in blocks]


async def test_a_chat_goes_on_after_a_restart(open_session: SessionOpener) -> None:
    thinking = {"type": "thinking", "thinking": "", "signature": "signed"}
    answer = {"type": "text", "text": "Hello."}
    replies = [
        SimulatedResponse(content=(thinking, answer), stop_reason="end_turn", usage=USAGE),
        text_reply("Bye.", usage=USAGE),
    ]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        async with open_session(server) as session:
            assert (await session.status()).phase is ChatPhase.READY
            finished = await last(session.send("Hi  there,\nyou"))
            record = session.record
        async with open_session(server, record) as session:
            await last(session.send("Bye"))
            turns, status = await session.turns(), await session.status()

    assert finished == TurnFinished(0.002, model_calls=1, context_tokens=1_100)
    assert record.title == "Hi there, you"
    second = server.journal.requests[1]
    assert second.system_text == "prompt"
    assert second.messages[1]["content"] == [thinking, answer]
    assert [(turn.number, turn.text) for turn in turns] == [(1, "Hi  there,\nyou"), (2, "Bye")]
    assert (status.phase, status.estimated_cost) == (ChatPhase.READY, pytest.approx(0.004))


async def test_a_waiting_question_survives_a_restart(
    open_session: SessionOpener, tmp_path: Path
) -> None:
    command = {"command": "echo ran >> count.txt"}
    replies = [
        tool_use_reply("bash", command),
        tool_use_reply("bash", command),
        text_reply("Done."),
    ]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        async with open_session(server) as session:
            first = await last(session.send("go"))
            record = session.record
        async with open_session(server, record) as session:
            status = await session.status()
            allowed = [command["command"]]
            finished = await last(session.answer(approval_of(first), allowed_commands=allowed))

    assert len(status.approval_requests) == 1
    assert status.phase is ChatPhase.AWAITING_APPROVAL
    assert isinstance(finished, TurnFinished)
    assert (tmp_path / "project" / "count.txt").read_text().split() == ["ran", "ran"]


async def test_approvals_share_the_budget_of_their_turn(open_session: SessionOpener) -> None:
    replies = [tool_use_reply("bash", {"command": f"echo {number}"}) for number in range(3)]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        async with open_session(server, max_model_calls=2) as session:
            first = await last(session.send("go"))
            second = await last(session.answer(approval_of(first)))
            with pytest.raises(ModelBudgetExceededError):
                await last(session.answer(approval_of(second)))

    assert len(server.journal.requests) == 2


async def test_a_cancelled_turn_is_repaired(open_session: SessionOpener, tmp_path: Path) -> None:
    commands = ("echo > started; sleep 3; echo > late", "echo > second")
    calls = multi_tool_use_reply([("bash", {"command": command}) for command in commands])
    replies = [calls, text_reply("I see."), text_reply("More.")]
    project = tmp_path / "project"
    with FakeModelServer(ScriptedPolicy(replies)) as server:
        async with open_session(server, mode="auto") as session:
            turn = asyncio.create_task(last(session.send("go")))
            while not (project / "started").exists():
                await asyncio.sleep(0.05)
            turn.cancel()
            with pytest.raises(asyncio.CancelledError):
                await turn

            assert (await session.status()).phase is ChatPhase.CUT_OFF
            await last(session.continue_turn())
            await last(session.send("next"))
            await asyncio.sleep(3)

    server.journal.assert_no_failures()
    assert [path.name for path in project.iterdir()] == ["started"]
    first_result, second_result = texts(server.journal.requests[1])[-2:]
    assert first_result.startswith("Interrupted: this call may have run")
    assert "did not run" in second_result


async def test_a_new_message_withdraws_a_question(
    open_session: SessionOpener, tmp_path: Path
) -> None:
    replies = [tool_use_reply("bash", {"command": "echo x > x"}), text_reply("Fine.")]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        async with open_session(server) as session:
            await last(session.send("go"))
            await last(session.send("Never mind."))
            status = await session.status()

    server.journal.assert_no_failures()
    assert (status.phase, status.approval_requests) == (ChatPhase.READY, ())
    assert list((tmp_path / "project").iterdir()) == []


async def test_a_branch_starts_before_a_message(open_session: SessionOpener) -> None:
    replies = [text_reply(f"Reply {number}.") for number in (1, 2, 3, 4)]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        async with open_session(server) as session:
            for name in ("one", "two", "three"):
                await last(session.send(name))
            branch = await session.branch(3)
            empty = await session.branch(1)
            with pytest.raises(ConfigurationError, match="no message 4; it has 3"):
                await session.branch(4)
            original = await session.turns()
        async with open_session(server, empty) as session:
            assert await session.turns() == ()
        async with open_session(server, branch) as session:
            assert (await session.status()).phase is ChatPhase.READY
            await last(session.send("other"))

    assert branch.title == "one"
    assert [turn.text for turn in original] == ["one", "two", "three"]
    assert texts(server.journal.requests[3]) == ["one", "Reply 1.", "two", "Reply 2.", "other"]


async def test_shortening_between_turns(open_session: SessionOpener) -> None:
    replies = [text_reply(text) for text in ("Reply.", "The summary.", "After.", "Branched.")]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        async with open_session(server) as session:
            await session.compact()  # Nothing to shorten: no call.
            await last(session.send("one"))
            shortened = await session.compact()
            assert (await session.status()).phase is ChatPhase.READY
            assert await session.compact() == shortened
            await last(session.send("two"))
            branch = await session.branch(2)
        async with open_session(server, branch) as session:
            await last(session.send("three"))

    for request, newest in zip(server.journal.requests[2:], ("two", "three"), strict=True):
        summary, message = texts(request)
        assert "The summary." in summary
        assert message == newest
