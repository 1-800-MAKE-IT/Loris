"""The commands of the interactive chat, as a person types them.

Contract under test (``slash_commands.py``, ``chat_commands.py``, ``menu.py``, ``command_names.py``,
``interactive_chat.py``):
- each command does what ``/help`` says, and a wrong argument is explained;
- the menu of chats opens, renames and deletes, and never deletes the open chat;
- another provider goes on with the same chat; one that cannot be opened changes nothing, and one
  that the chat is too long for is not opened;
- auto-compact is set for every chat from then on;
- ``/init`` sends the request for an ``AGENTS.md``.
"""

import re
from collections.abc import Callable, Coroutine
from typing import Any

from base_harness.testing import (
    FakeModelServer,
    ScriptedPolicy,
    SimulatedReply,
    rate_limited,
    text_reply,
    tool_use_reply,
)

type Chat = Callable[..., Coroutine[Any, Any, str]]

ENTER = "\r"
DOWN = "\x1b[B"
CONTROL_U = "\x15"  # Clears the line.
CONTROL_C = "\x03"


def lines(*typed: str) -> str:
    return "".join(line + ENTER for line in typed)


async def test_messages_and_branches(chat: Chat) -> None:
    replies = [text_reply(f"Reply {number}.") for number in (1, 2, 3)]
    typed = lines("one", "two", "/history", "/branch 2", " and more", "/history 2", "/history 9")

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        shown = await chat(server, typed + lines("/chats 2", "/new", "/history", "/nope", "/exit"))

    assert "1  one\n2  two" in shown
    branched = str(server.journal.requests[2].messages)
    assert "Reply 1." in branched
    assert "'two and more'" in branched  # The old message was there to be changed.
    assert "There is no message 9; there are 2." in shown
    assert shown.count("Reply 2.") == 2  # When it was written, and when its chat was reopened.
    assert "There is no message yet." in shown
    assert "There is no command /nope." in shown


async def test_the_menu_of_chats(chat: Chat) -> None:
    replies = [text_reply(f"Reply {number}.") for number in (1, 2)]
    first = lines("/chats", "one", "/clear", "two")
    # In the menu "two" is first and open, and "one" second. A renamed chat moves up, marked.
    rename = "/chats" + ENTER + DOWN + "r" + CONTROL_U + "better" + ENTER + "dn" + ENTER + CONTROL_C
    delete_open = "/chats" + ENTER + DOWN + "d" + CONTROL_C

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        shown = await chat(server, first + rename + delete_open + lines("/quit"))
        # Changed last, so first in the menu.
        opened = await chat(server, "/resume" + ENTER + ENTER + lines("/status", "/exit"))
        deleted = await chat(server, "/chats" + ENTER + "dy" + ENTER + ENTER + lines("/exit"))

    assert "There is no chat yet." in shown
    assert "This chat is open. Go to another one first" in shown
    assert "Chat     better" in opened
    assert "Reply 1." in opened
    assert "Reply 2." in deleted  # Only "two" was left to open.
    assert "Reply 1." not in deleted


async def test_the_title_and_the_first_message(chat: Chat) -> None:
    typed = lines("/rename", "/rename my work", "hello", "/status", "/rename other", "/exit")

    with FakeModelServer(ScriptedPolicy([text_reply("Hi.")])) as server:
        shown = await chat(server, typed)

    assert "/rename TITLE gives this chat a title" in shown
    assert "Chat     my work" in shown
    assert "Title: other" in shown


async def test_another_provider_goes_on_with_the_chat(chat: Chat, monkeypatch: Any) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    replies = [text_reply("Reply 1."), text_reply("Reply 2.")]
    typed = lines("one", "/compact auto off", "/model openai", "/status", "/model nope", "/model")
    typed += lines("", "/model local", "two")

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        shown = await chat(server, typed + lines("/status", "/exit"), mode="edits")

    assert re.search("Error: .*key", shown)
    assert "tokens. Auto-compact is off" in shown  # Still, after the provider without a key.
    assert "There is no nope; there are anthropic" in shown
    assert "Model: claude-sonnet-5-6 (anthropic)." in shown
    second = server.journal.requests[1]
    assert second.model_identifier == "qwen4"  # Its name at the local server.
    assert "Reply 1." in str(second.messages)
    assert "qwen4-35b (local)" in shown
    assert "Mode     edits" in shown


async def test_a_long_chat_stays_with_its_model(chat: Chat) -> None:
    reply = text_reply("Long.", usage={"input_tokens": 60_000, "output_tokens": 10})

    with FakeModelServer(ScriptedPolicy([reply])) as server:
        shown = await chat(server, lines("one", "/model local", "/status", "/exit"))

    assert "local takes chats up to 40,000 tokens, and this has 60,010." in shown
    assert "claude-sonnet-5-6 (anthropic)" in shown


async def test_a_result_after_the_last_reply_counts_too(chat: Chat) -> None:
    usage = {"input_tokens": 38_000, "output_tokens": 10}
    command = {"command": "printf 'word %.0s' $(seq 3000)"}
    replies: list[SimulatedReply] = [
        tool_use_reply("bash", command, usage=usage),
        rate_limited(),
    ]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        shown = await chat(server, lines("one", "/model local", "/exit"), mode="auto")

    assert re.search(r"local takes chats up to 40,000 tokens, and this has 4\d,\d{3}\.", shown)


async def test_auto_compact_and_the_mode_are_kept(chat: Chat) -> None:
    typed = ["/compact auto 60000", "/new", "/status", "/compact auto off", "/context"]
    typed += ["/compact auto on", "/compact auto 5", "/mode edits", "/new", "/cost"]
    typed += ["/mode nope", "/help"]

    with FakeModelServer(ScriptedPolicy([])) as server:
        shown = await chat(server, lines(*typed) + "/mode" + ENTER + DOWN + ENTER + lines("/exit"))

    assert "Context  0 tokens. Auto-compact at 60,000 tokens" in shown
    assert "Context  0 tokens. Auto-compact is off" in shown
    assert "Auto-compact at 75,000 tokens." in shown
    assert "a size of at least 20,000." in shown
    assert "Mode     edits" in shown  # It stays in the new chat.
    assert "There is no mode nope" in shown
    assert re.search("/new +/clear +start a new chat", shown)
    assert "Approval mode: auto." in shown  # The one below "edits".


async def test_init_asks_for_an_instruction_file(chat: Chat) -> None:
    with FakeModelServer(ScriptedPolicy([text_reply("Written.")])) as server:
        shown = await chat(server, lines("/init", "/exit"))

    assert "Write an `AGENTS.md`" in str(server.journal.requests[0].messages)
    assert "Written." in shown
