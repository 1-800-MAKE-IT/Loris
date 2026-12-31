"""The worker, inside a whole program: real graph, SQLite file, tools and processes.

Contract under test (``worker.py``, ``agents.py``, ``review_node.py``, approvals at any depth):
- a worker that needs approval really stops, also over a restart, and each step happens once;
- "always" holds for later calls of the worker and of the main agent;
- "no" holds after a change of mode; a new message drops the question, and the main agent is told
  that files may have changed;
- the work is reviewed once: a rejection goes back to the worker, and its next report is final;
- the main agent gets the report and nothing else of the worker;
- a poor brief costs no model call, and a worker that never ends is stopped.

The model is scripted per agent, by a phrase of its system prompt.
"""

from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any

from base_harness.testing import (
    FakeModelServer,
    RoutedPolicy,
    ScriptedPolicy,
    SimulatedReply,
    text_reply,
    tool_use_reply,
)
from loris.chats import ApprovalNeeded, ChatPhase, ChatSession, ChatUpdate

type Opener = Callable[..., AbstractAsyncContextManager[ChatSession]]

BRIEF = {"task": "Write one and two.", "context": "ran.txt is new.", "done_when": "Both exist."}
ACCEPTED = text_reply('{"approved": true, "feedback": ""}')


def writes(word: str) -> SimulatedReply:
    """Return a new call each time: no two calls have the same identifier."""
    return tool_use_reply("bash", {"command": f"echo {word} >> ran.txt"})


STEPS = [writes("one"), writes("two"), text_reply("Both are written.")]


def agents(
    worker: Sequence[SimulatedReply],
    *,
    verdicts: Sequence[SimulatedReply] = (ACCEPTED,),
    main: Sequence[SimulatedReply] | None = None,
) -> RoutedPolicy:
    main = main or [tool_use_reply("delegate_to_worker", BRIEF), text_reply("All done.")]

    return RoutedPolicy(
        {
            "You check the finished work of worker": ScriptedPolicy(verdicts),
            "You are the worker": ScriptedPolicy(worker),
            "You are Loris": ScriptedPolicy(main),
        }
    )


def requests_of(server: FakeModelServer, phrase: str) -> list[Any]:
    return [request for request in server.journal.requests if phrase in request.system_text]


async def follow(updates: AsyncIterator[ChatUpdate]) -> ChatUpdate:
    return [update async for update in updates][-1]


async def answer(
    session: ChatSession, approved: bool, *, allowed_commands: Sequence[str] = ()
) -> ChatUpdate:
    requests = (await session.status()).approval_requests
    decision: Any = {"approved": approved, "feedback": ""}

    return await follow(
        session.answer(
            {request["tool_call_identifier"]: decision for request in requests},
            allowed_commands=allowed_commands,
        )
    )


async def test_a_worker_stops_for_each_approval_and_repeats_nothing(
    open_program: Opener, tmp_path: Path
) -> None:
    written = tmp_path / "project" / "ran.txt"

    with FakeModelServer(agents(STEPS)) as server:
        async with open_program(server) as session:
            asked = await follow(session.send("go"))
        assert isinstance(asked, ApprovalNeeded)
        assert [request["agent_name"] for request in asked.requests] == ["worker"]
        assert not written.exists()

        async with open_program(server, again=True) as session:
            assert isinstance(await answer(session, True), ApprovalNeeded)
        assert written.read_text(encoding="utf-8").split() == ["one"]

        async with open_program(server, again=True) as session:
            await answer(session, True)
            assert (await session.status()).phase is ChatPhase.READY

    server.journal.assert_no_failures()
    assert written.read_text(encoding="utf-8").split() == ["one", "two"]
    assert len(server.journal.requests) == 6  # Two of the main agent, three replies, one verdict.
    main = requests_of(server, "You are Loris")[-1]
    assert "Both are written." in str(main.messages)
    assert "echo one" not in str(main.messages)
    [worker, *_] = requests_of(server, "You are the worker")
    assert worker.last_user_text == (
        "# Task\n\nWrite one and two.\n\n# Context\n\nran.txt is new.\n\n# Done when\n\nBoth exist."
    )
    assert not [name for name in worker.tool_names if name.startswith("delegate_")]


async def test_no_holds_when_the_mode_changes_meanwhile(
    open_program: Opener, tmp_path: Path
) -> None:
    with FakeModelServer(agents([STEPS[0], text_reply("Refused.")])) as server:
        async with open_program(server) as session:
            await follow(session.send("go"))
            session.approval_mode = "auto"
            await answer(session, False)
            assert (await session.status()).phase is ChatPhase.READY

    assert not (tmp_path / "project" / "ran.txt").exists()


async def test_always_holds_for_the_rest_of_the_worker_and_the_chat(open_program: Opener) -> None:
    again = [writes("one"), writes("two"), writes("one"), text_reply("Done.")]
    main = [tool_use_reply("delegate_to_worker", BRIEF), writes("two"), text_reply("All done.")]

    with FakeModelServer(agents(again, main=main)) as server:
        async with open_program(server) as session:
            await follow(session.send("go"))
            await answer(session, True, allowed_commands=["echo one >> ran.txt"])
            await answer(session, True, allowed_commands=["echo two >> ran.txt"])
            assert (await session.status()).phase is ChatPhase.READY

    server.journal.assert_no_failures()


async def test_a_dropped_question_says_that_files_may_have_changed(open_program: Opener) -> None:
    main = [tool_use_reply("delegate_to_worker", BRIEF), text_reply("Stopped.")]

    with FakeModelServer(agents(STEPS, main=main)) as server:
        async with open_program(server) as session:
            await follow(session.send("go"))
            await answer(session, True)
            await follow(session.send("stop, do this instead"))

    result = str(server.journal.requests[-1].messages[-1])
    assert "may have run" in result
    assert "did not run" not in result


async def test_rejected_work_goes_back_once(open_program: Opener) -> None:
    rejected = text_reply('```json\n{"approved": false, "feedback": "b.txt was missed."}\n```')
    replies = [text_reply("Done."), text_reply("Now b.txt too.")]

    with FakeModelServer(agents(replies, verdicts=[rejected])) as server:
        async with open_program(server, mode="auto") as session:
            await follow(session.send("go"))

    server.journal.assert_no_failures()
    [verifier] = requests_of(server, "You check the finished work")
    assert "Write one and two." in verifier.last_user_text
    assert "b.txt was missed." in requests_of(server, "You are the worker")[1].last_user_text
    assert "Now b.txt too." in str(requests_of(server, "You are Loris")[1].messages)


async def test_a_poor_brief_and_an_endless_worker_are_sent_back(open_program: Opener) -> None:
    write = {"path": "a.txt", "content": "x"}
    main = [
        tool_use_reply("delegate_to_worker", {"task": "Do it."}),
        tool_use_reply("delegate_to_worker", BRIEF),
        text_reply("I see."),
    ]
    endless = [tool_use_reply("write_file", write), *STEPS[:2]]

    with FakeModelServer(agents(endless, main=main)) as server:
        async with open_program(server, mode="auto", worker_max_replies=2) as session:
            await follow(session.send("go"))

    _, poor, stopped = requests_of(server, "You are Loris")
    assert "done_when" in str(poor.messages[-1])
    assert "unfinished after 2 replies. It worked on a.txt" in str(stopped.messages[-1])
    assert len(requests_of(server, "You are the worker")) == 2
