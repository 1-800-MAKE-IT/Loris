"""Approvals inside a turn: nothing runs before the user has decided.

Contract under test (``approval_node.py``, ``tool_node.py``):
- every call of a reply that needs approval is asked about at once, before any call runs;
- an approved call runs, and a refused one gives the model the user's words;
- a call left undecided is asked about again and has not run;
- a refusal counts even when the mode was changed to ``auto`` before the answer;
- a decision about one reply says nothing about the next.
"""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import replace
from pathlib import Path
from typing import Any

from langgraph.types import Command

from base_harness.testing import (
    FakeModelServer,
    ScriptedPolicy,
    multi_tool_use_reply,
    text_reply,
    tool_use_reply,
)
from loris.conversation import new_chat_state, user_entry

type ChatOpener = Callable[..., AbstractAsyncContextManager[Any]]

FIRST_TURN = {**new_chat_state("prompt"), "entries": [user_entry("go")]}


RESUME: Command[Any] = Command(resume=True)


def answers(**decisions: tuple[bool, str]) -> dict[str, dict[str, object]]:
    return {
        identifier: {"approved": approved, "feedback": feedback}
        for identifier, (approved, feedback) in decisions.items()
    }


async def requests_of(chat: Any, config: Any) -> list[dict[str, Any]]:
    snapshot = await chat.graph.aget_state(config)
    return [request for item in snapshot.interrupts for request in item.value]


async def test_decisions_are_asked_for_together_and_followed(
    open_chat: ChatOpener, tmp_path: Path
) -> None:
    calls = [
        ("write_file", {"path": "yes.txt", "content": "1"}),
        ("search_files", {}),
        ("bash", {"command": "echo 1 > no.txt"}),
    ]
    replies = [multi_tool_use_reply(calls), text_reply("Done.")]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        async with open_chat(server) as chat:
            config = chat.config()
            await chat.run(FIRST_TURN, config)
            write, command = await requests_of(chat, config)
            assert (write["reason"], command["reason"]) == ("changes a file", "runs a command")
            assert command["arguments"] == {"command": "echo 1 > no.txt"}
            assert list(tmp_path.iterdir()) == []

            # ---- One decision is missing: only that call is asked about again ----
            write_id = write["question_identifier"]
            await chat.run(RESUME, chat.config(decisions=answers(**{write_id: (True, "")})))
            [again] = await requests_of(chat, config)
            assert again == {**command, "question_identifier": again["question_identifier"]}
            assert list(tmp_path.iterdir()) == []

            # ---- Complete: the refusal reaches the model ----
            decisions = answers(**{again["question_identifier"]: (False, "Use a tool.")})
            state, _ = await chat.run(RESUME, chat.config(decisions=decisions))

    assert [path.name for path in tmp_path.iterdir()] == ["yes.txt"]
    refusal = state["entries"][4]["message"]["content"][0]
    assert refusal["is_error"]
    assert refusal["content"].endswith("so it did not run. They said: Use a tool.")
    assert state["entries"][-1]["origin"] == "model"


async def test_a_refusal_counts_after_the_mode_was_changed(
    open_chat: ChatOpener, tmp_path: Path
) -> None:
    replies = [
        tool_use_reply("bash", {"command": "echo 1 > first.txt"}),
        tool_use_reply("bash", {"command": "echo 1 > second.txt"}),
        text_reply("Done."),
    ]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        async with open_chat(server) as chat:
            await chat.run(FIRST_TURN, chat.config("ask"))
            [request] = await requests_of(chat, chat.config("ask"))
            refused = answers(**{request["question_identifier"]: (False, "")})
            state, _ = await chat.run(RESUME, chat.config("auto", decisions=refused))

    assert [path.name for path in tmp_path.iterdir()] == ["second.txt"]
    assert state["approvals"] == {}


async def test_two_calls_with_one_identifier_are_two_questions(
    open_chat: ChatOpener, tmp_path: Path
) -> None:
    calls = [("bash", {"command": f"echo 1 > {name}.txt"}) for name in ("refused", "approved")]
    reply = multi_tool_use_reply(calls)
    same = replace(reply, content=tuple({**block, "id": "call_0"} for block in reply.content))

    with FakeModelServer(ScriptedPolicy([same, text_reply("Done.")])) as server:
        async with open_chat(server) as chat:
            await chat.run(FIRST_TURN, chat.config())
            first, second = await requests_of(chat, chat.config())
            names = (first["question_identifier"], second["question_identifier"])
            decisions = answers(**{names[0]: (False, ""), names[1]: (True, "")})
            await chat.run(RESUME, chat.config(decisions=decisions))

    server.journal.assert_no_failures()
    assert [path.name for path in tmp_path.iterdir()] == ["approved.txt"]
