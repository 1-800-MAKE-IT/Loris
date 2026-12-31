"""The interactive chat as a person uses it: typed keys in, screen text out.

Contract under test (``interactive_chat.py``, ``screen.py``, ``user_input.py``,
``slash_commands.py``, ``interrupts.py``):
- a turn shows its text, tool calls, failures and changes, and its cost;
- a call runs only after ``y`` or ``a``; ``a`` covers the same command later; ``n`` carries a
  reason; Ctrl+C there runs nothing, and an empty line asks again;
- Ctrl+C during a command stops it, twice in a row too, and an empty line goes on;
- an error is shown and the chat stays usable;
- Shift+Tab changes the mode, and never to ``auto``;
- several lines are one message, and every command does what ``/help`` says.
"""

import asyncio
import re
import signal
import threading
import time
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

from base_harness.testing import (
    FakeModelServer,
    ScriptedPolicy,
    SimulatedError,
    SimulatedResponse,
    multi_tool_use_reply,
    rate_limited,
    text_reply,
    tool_use_reply,
)

type Chat = Callable[..., Coroutine[Any, Any, str]]

ENTER = "\r"
ALT_ENTER = "\x1b\r"
CONTROL_C = "\x03"
LEAVE = "\x04"
SHIFT_TAB = "\x1b[Z"


def bash(command: str) -> SimulatedResponse:
    return tool_use_reply("bash", {"command": command})


async def test_a_turn_is_shown_with_its_approvals(chat: Chat, project: Path) -> None:
    edit = {"path": "a.txt", "old_text": "one", "new_text": "two"}
    commands = ("echo one > a.txt", "echo bad >&2; false")
    calls = [("bash", {"command": command}) for command in commands]
    replies = [
        multi_tool_use_reply(calls),
        bash("echo one > a.txt"),
        tool_use_reply("edit_file", edit),
        text_reply("**Done.** \x1b[2J <your-token>\n\n<b>All</b> of it."),
    ]
    typed = [f"line one{ALT_ENTER}line two", "a", "yes and also the docs", "y", "n not now"]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        shown = await chat(server, ENTER.join(typed) + ENTER + LEAVE)

    server.journal.assert_no_failures()
    assert "line one\\nline two" in str(server.journal.requests[0].messages[-1])
    assert "bash runs a command (1 of 2)\n  command: echo one > a.txt" in shown
    assert "$ bash  echo bad >&2; false  ✗" in shown
    assert "  bad\n  [exit code 1]" in shown
    assert shown.count("runs a command") == 2  # The third call was allowed by the first answer.
    assert "edit_file changes a file\n  path: a.txt\n  -one\n  +two" in shown
    assert "not now" in str(server.journal.requests[3].messages[-1])
    assert (project / "a.txt").read_text(encoding="utf-8") == "one\n"
    assert "\nDone. \\x1b[2J <your-token>\n\n<b>All</b> of it." in shown
    assert re.search(r"s · 4 agent turns · 4 tool calls · \$[\d.]+ · context \S+ \d+%", shown)
    assert "\n0.0s ·" not in shown


async def test_a_question_left_open_is_asked_again(chat: Chat, project: Path) -> None:
    replies = [bash("echo 1 >> made.txt"), text_reply("Good.")]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        first = await chat(server, "go" + ENTER + CONTROL_C + LEAVE)
        assert not (project / "made.txt").exists()
        second = await chat(server, "/chats 1" + ENTER + ENTER + "y" + ENTER + LEAVE)

    assert "A call waits for approval." in first
    assert "Your last chat did not finish: go" in second
    assert "Good." in second
    assert (project / "made.txt").read_text(encoding="utf-8") == "1\n"


async def test_control_c_stops_the_work_and_not_the_program(chat: Chat, project: Path) -> None:
    replies = [bash("echo > started; sleep 20; echo > late"), text_reply("Going on.")]

    def press_twice() -> None:
        while not (project / "started").exists():
            time.sleep(0.05)
        signal.raise_signal(signal.SIGINT)
        signal.raise_signal(signal.SIGINT)

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        running = asyncio.create_task(
            chat(server, "go" + ENTER + ENTER + LEAVE, mode="auto"), name="chat"
        )
        presser = threading.Thread(target=press_twice)
        presser.start()
        shown = await running
        presser.join()

    assert "Stopped. Enter goes on from here" in shown
    assert "Going on." in shown
    assert "Interrupted: this call may have run" in str(server.journal.requests[1].messages)
    assert not (project / "late").exists()


async def test_an_error_leaves_the_chat_usable(chat: Chat) -> None:
    replies: list[SimulatedResponse | SimulatedError] = [rate_limited(), text_reply("Back.")]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        shown = await chat(server, "go" + ENTER + ENTER + CONTROL_C + CONTROL_C)

    assert "Error: anthropic: " in shown
    assert "Stopped. Enter goes on" in shown
    assert "Back." in shown
    assert "Ctrl+C again leaves." in shown


async def test_the_commands(chat: Chat) -> None:
    replies = [text_reply(f"Reply {number}.") for number in (1, 2, 3)]
    typed = [
        "one",
        "two",
        "/history",
        "/branch 2",
        " and more",
        "/history 2",
        "/history 9",
        "/chats",
    ]
    typed += ["/chats 2", "/mode edits", "/new", "/status", "/history", "/nope", "/help", "/exit"]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        shown = await chat(server, "".join(line + ENTER for line in typed))

    assert "1  one\n2  two" in shown
    branched = str(server.journal.requests[2].messages)
    assert "Reply 1." in branched
    assert "'two and more'" in branched  # The old message was there to be changed.
    assert "There is no message 9; there are 2." in shown
    assert shown.count("Reply 2.") == 2  # When it was written, and when its chat was reopened.
    assert "Approval mode: edits." in shown
    assert "claude-sonnet-5-6 (anthropic)" in shown
    assert "Mode     edits" in shown  # It stays in the new chat.
    assert "There is no message yet." in shown
    assert "There is no command /nope." in shown
    assert "/compact  shorten the conversation now" in shown


async def test_shift_tab_goes_round_the_modes_without_auto(chat: Chat) -> None:
    typed = "".join(f"{SHIFT_TAB}/status{ENTER}" for _ in range(3)) + LEAVE

    with FakeModelServer(ScriptedPolicy([])) as server:
        shown = await chat(server, typed)
        from_auto = await chat(server, f"{SHIFT_TAB}/status{ENTER}{LEAVE}", mode="auto")

    assert re.findall(r"Mode +(\w+)", shown) == ["edits", "plan", "ask"]
    assert re.findall(r"Mode +(\w+)", from_auto) == ["plan"]
