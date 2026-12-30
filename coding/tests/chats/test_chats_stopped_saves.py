"""A chat stopped at any moment of a turn, above all while a step is being saved.

Contract under test (``ChatThread.repaired_state``, ``results_for_interrupted_calls``):
- LangGraph saves a step in two writes. A turn stopped at the start of any write, of either kind,
  leaves a chat that takes the next message, and the provider accepts every request;
- what the user refused is still told to the model when the refusal was not saved yet;
- the command never runs twice, and an answer is taken only while a question waits;
- a call that waited for approval is not reported as one that may have run.

The fake server refuses what the real one refuses: a call without a result, a result without its
call, and results that do not come first.
"""

import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from base_harness.errors import ConfigurationError
from base_harness.testing import FakeModelServer, ScriptedPolicy, text_reply, tool_use_reply
from coding_harness.chats import ApprovalNeeded, ChatSession, ChatUpdate

type SessionOpener = Callable[..., AbstractAsyncContextManager[Any]]

STOPS = [(name, number) for name in ("aput", "aput_writes") for number in range(1, 7)]


async def last(updates: AsyncIterator[ChatUpdate]) -> ChatUpdate:
    return [update async for update in updates][-1]


async def whole_turn(session: ChatSession, *, approved: bool) -> None:
    """Send a message and answer its question."""
    asked = await last(session.send("go"))
    assert isinstance(asked, ApprovalNeeded)
    decision = {"approved": approved, "feedback": "" if approved else "Not now."}
    identifier = asked.requests[0]["tool_call_identifier"]
    await last(session.answer({identifier: decision}))  # type: ignore[dict-item]


@pytest.mark.parametrize("approved", [True, False])
@pytest.mark.parametrize("has_history", [True, False])
@pytest.mark.parametrize("stop", STOPS)
async def test_a_turn_stopped_while_saving_leaves_a_usable_chat(
    open_session: SessionOpener,
    tmp_path: Path,
    *,
    monkeypatch: pytest.MonkeyPatch,
    stop: tuple[str, int],
    has_history: bool,
    approved: bool,
) -> None:
    write_name, write_number = stop
    call = tool_use_reply("bash", {"command": "echo ran >> count.txt"})
    texts = [text_reply(f"Reply {number}.") for number in range(4)]
    replies = [*texts[:has_history], call, *texts[has_history:]]
    original = getattr(AsyncSqliteSaver, write_name)
    count = 0

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        async with open_session(server) as session:
            if has_history:
                await last(session.send("before"))

            turn = asyncio.create_task(whole_turn(session, approved=approved))

            async def stop_at_this_write(*arguments: Any, **options: Any) -> Any:
                nonlocal count
                count += 1
                if count == write_number:
                    asyncio.get_running_loop().call_soon(turn.cancel)
                return await original(*arguments, **options)

            monkeypatch.setattr(AsyncSqliteSaver, write_name, stop_at_this_write)
            await asyncio.wait([turn])
            monkeypatch.setattr(AsyncSqliteSaver, write_name, original)
            record = session.record

        async with open_session(server, record) as session:
            await last(session.send("again"))

    server.journal.assert_no_failures()
    ran = tmp_path / "project" / "count.txt"
    assert not ran.exists() or (approved and ran.read_text(encoding="utf-8") == "ran\n")


async def test_only_a_waiting_question_can_be_answered(
    open_session: SessionOpener, tmp_path: Path
) -> None:
    replies = [tool_use_reply("bash", {"command": "echo x > x"}), text_reply("Fine.")]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        async with open_session(server) as session:
            with pytest.raises(ConfigurationError, match="message is empty"):
                await last(session.send(" \n"))
            asked = await last(session.send("go"))
            await last(session.send("Never mind."))
            assert isinstance(asked, ApprovalNeeded)
            identifier = asked.requests[0]["tool_call_identifier"]
            with pytest.raises(ConfigurationError, match="No call waits"):
                await last(session.answer({identifier: {"approved": True, "feedback": ""}}))

    server.journal.assert_no_failures()
    assert "it did not run" in str(server.journal.requests[1].messages)
    assert "may have run" not in str(server.journal.requests[1].messages)
    assert list((tmp_path / "project").iterdir()) == []
