"""What happens when something goes wrong around a worker, inside a whole program.

Contract under test (``chat_thread.py``, ``approval_node.py``, ``review_node.py``, ``worker.py``):
- an answered question never comes back: not after Ctrl+C in the approved command, and not after a
  failed model call. The command runs once;
- an answer is good for one question, also when the server gives a later call the same identifier;
- a worker that waits when the mode becomes ``plan`` still reports what it did;
- a reviewer without a usable verdict does not lose the report, and the main agent is told;
- a worker is stopped after its replies, discarded ones included, and what it said, what its
  reviewer missed and which files really changed reach the main agent.

The model is scripted per agent (``conftest.py``).
"""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, suppress
from dataclasses import replace
from pathlib import Path

import pytest

from base_harness.errors import HarnessError
from base_harness.testing import (
    FakeModelServer,
    RoutedPolicy,
    SimulatedReply,
    max_tokens_reply,
    overloaded,
    text_reply,
    tool_use_reply,
)
from loris.chats import ApprovalNeeded, ChatPhase, ChatSession, ChatUpdate

type Opener = Callable[..., AbstractAsyncContextManager[ChatSession]]
type Agents = Callable[..., RoutedPolicy]
type Answerer = Callable[..., Awaitable[ChatUpdate]]


def runs(command: str, *, identifier: str = "") -> SimulatedReply:
    """Return a call of ``bash``, with the identifier a server might use again."""
    reply = tool_use_reply("bash", {"command": command})

    if not identifier:
        return reply

    return replace(reply, content=tuple({**block, "id": identifier} for block in reply.content))


async def follow(updates: AsyncIterator[ChatUpdate]) -> ChatUpdate:
    return [update async for update in updates][-1]


def main_was_told(server: FakeModelServer) -> str:
    """Return the last message the main agent got."""
    requests = [r for r in server.journal.requests if "You are Loris" in r.system_text]
    return str(requests[-1].messages[-1])


async def test_ctrl_c_in_an_approved_command_does_not_ask_again(
    open_program: Opener, tmp_path: Path, agents: Agents, answer: Answerer
) -> None:
    written = tmp_path / "project" / "ran.txt"
    worker = [runs("echo one >> ran.txt; sleep 30; echo late >> ran.txt")]

    with FakeModelServer(agents(worker)) as server:
        async with open_program(server) as session:
            await follow(session.send("go"))
            answering = asyncio.ensure_future(answer(session, True))

            while not written.exists():
                await asyncio.sleep(0.05)

            answering.cancel()
            await asyncio.wait([answering])
            assert (await session.status()).phase is ChatPhase.CUT_OFF

        async with open_program(server, again=True) as session:
            assert (await session.status()).approval_requests == ()
            await follow(session.continue_turn())

    assert written.read_text(encoding="utf-8").split() == ["one"]
    assert "may have run" in main_was_told(server)


async def test_a_failed_call_after_an_answer_does_not_ask_again(
    open_program: Opener, tmp_path: Path, agents: Agents, answer: Answerer
) -> None:
    with FakeModelServer(agents([runs("echo one >> ran.txt"), overloaded()])) as server:
        async with open_program(server) as session:
            await follow(session.send("go"))

            with pytest.raises(HarnessError):
                await answer(session, True)

            assert (await session.status()).phase is ChatPhase.CUT_OFF

    assert (tmp_path / "project" / "ran.txt").read_text(encoding="utf-8").split() == ["one"]


@pytest.mark.parametrize("approved", [True, False])
@pytest.mark.parametrize("asks", ["main", "worker"])
async def test_an_answer_does_not_hold_for_a_later_call_with_its_identifier(
    open_program: Opener,
    tmp_path: Path,
    agents: Agents,
    answer: Answerer,
    *,
    asks: str,
    approved: bool,
) -> None:
    first = runs("echo one >> ran.txt", identifier="call_0")
    second = runs("echo unasked >> ran.txt", identifier="call_0")
    script = agents([], main=[first, second]) if asks == "main" else agents([first, second])

    with FakeModelServer(script) as server:
        async with open_program(server) as session:
            await follow(session.send("go"))

            # The fake server, like the real one, may refuse the repeated identifier by itself.
            with suppress(HarnessError):
                assert isinstance(await answer(session, approved), ApprovalNeeded)

    written = tmp_path / "project" / "ran.txt"
    assert "unasked" not in (written.read_text(encoding="utf-8") if written.exists() else "")


async def test_plan_mode_lets_a_waiting_worker_report(
    open_program: Opener, tmp_path: Path, agents: Agents, answer: Answerer
) -> None:
    worker = [runs("echo one >> ran.txt"), runs("echo two >> ran.txt"), text_reply("Only one.")]

    with FakeModelServer(agents(worker)) as server:
        async with open_program(server) as session:
            await follow(session.send("go"))
            await answer(session, True)
            session.approval_mode = "plan"
            await answer(session, True)

    assert "Only one." in main_was_told(server)
    assert (tmp_path / "project" / "ran.txt").read_text(encoding="utf-8").split() == ["one"]


async def test_a_report_without_a_verdict_is_marked(open_program: Opener, agents: Agents) -> None:
    verdicts = [text_reply("Looks good to me."), max_tokens_reply("{")]

    with FakeModelServer(agents([text_reply("My report.")], verdicts=verdicts)) as server:
        async with open_program(server) as session:
            await follow(session.send("go"))

    assert "My report." in main_was_told(server)
    assert "Nobody checked this" in main_was_told(server)


async def test_a_worker_stopped_after_a_rejection_passes_on_what_is_known(
    open_program: Opener, agents: Agents
) -> None:
    refused = tool_use_reply("read_file", {"path": "missing.txt"})
    failed = tool_use_reply("edit_file", {"path": "b.txt", "old_text": "x", "new_text": "y"})
    rejected = text_reply('{"approved": false, "feedback": "b.txt was missed."}')
    worker = [refused, failed, text_reply("My report.")]

    with FakeModelServer(agents(worker, verdicts=[rejected])) as server:
        async with open_program(server, mode="auto", worker_max_replies=3) as session:
            await follow(session.send("go"))

    told = main_was_told(server)
    assert "changed nothing with its file tools" in told
    assert "My report." in told
    assert "Its reviewer said: b.txt was missed." in told


async def test_discarded_replies_count(open_program: Opener, agents: Agents) -> None:
    with FakeModelServer(agents([max_tokens_reply("x") for _ in range(5)])) as server:
        async with open_program(server, worker_max_replies=2) as session:
            await follow(session.send("go"))

    assert "unfinished after 2 replies" in main_was_told(server)
