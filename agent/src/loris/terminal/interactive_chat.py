"""The interactive program: goes from one chat to the next until the user leaves.

Contract
--------
- ``async chat_on_providers(provider, open_harness, *, screen, user_input, approval_mode)``: starts
  a new chat, and returns when the user leaves. ``open_harness(name)`` opens the program on a
  provider. ``/model`` closes it and goes on with the same chat on another one, or stays when that
  one cannot be opened.
- ``async chat_in_terminal(harness, start, *, screen, user_input, options) -> NextChat``: the same
  on one provider, until the user leaves or picks another. ``start`` of ``None`` is the start of the
  program.

Every new chat begins with the banner. The user's choices stay when they go to another chat; what
depends on the model, the size for auto-compact, begins again with another provider. A chat that
does not open, for example because another terminal has it, is explained, and the user stays where
they were.

When the last chat of this folder was cut off, the user is told how to open it.

This module does NOT run a chat (``terminal_chat.py``), draw (``screen.py``) or read keys
(``user_input.py``).
"""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

from base_harness.errors import HarnessError
from loris.application import Loris
from loris.chats import ChatOptions, ChatPhase, ChatRecord
from loris.conversation import ApprovalMode
from loris.terminal.next_step import Leave, NextChat, OpenChat
from loris.terminal.screen import Screen
from loris.terminal.terminal_chat import TerminalChat
from loris.terminal.user_input import UserInput

type HarnessOpener = Callable[[str], AbstractAsyncContextManager[Loris]]


async def chat_on_providers(
    provider: str,
    open_harness: HarnessOpener,
    *,
    screen: Screen,
    user_input: UserInput,
    approval_mode: ApprovalMode | None,
) -> None:
    """Chat until the user leaves, on one provider after another."""
    last_provider: str | None = None
    options: ChatOptions | None = None  # Of that provider.
    start: OpenChat | None = None

    while True:
        try:
            async with open_harness(provider) as harness:
                if options is None or provider != last_provider:
                    mode = options.approval_mode if options else approval_mode
                    options = harness.chat_options(mode)

                last_provider = provider
                next_chat = await chat_in_terminal(
                    harness, start, screen=screen, user_input=user_input, options=options
                )
        except HarnessError as error:
            # The other provider cannot be used, for example because its key is not set.
            if last_provider in (None, provider):
                raise

            screen.show_error(error)
            provider = last_provider
            continue

        if isinstance(next_chat, Leave):
            return

        start = next_chat
        provider = next_chat.provider or provider


async def chat_in_terminal(
    harness: Loris,
    start: OpenChat | None,
    *,
    screen: Screen,
    user_input: UserInput,
    options: ChatOptions,
) -> NextChat:
    """Chat until the user leaves, or goes on with another provider."""
    if start is None:
        await _point_to_unfinished_chat(harness, screen)
        start = OpenChat(None)

    current: ChatRecord | None = None
    target, draft = start.record, start.draft

    while True:
        try:
            async with harness.open_chat(target, options) as session:
                if target is None:
                    screen.show_banner(
                        model=harness.settings.main_model.model_identifier,
                        mode=options.approval_mode,
                        folder=harness.dependencies.workspace.root,
                    )

                terminal_chat = TerminalChat(session, harness, screen, user_input)
                next_chat = await terminal_chat.run(draft)
                current = session.record
        except HarnessError as error:
            # The chat did not open, for example because another terminal has it.
            if target == current:
                raise

            screen.show_error(error)
            target, draft = current, ""
            continue

        if isinstance(next_chat, Leave) or next_chat.provider:
            return next_chat

        target, draft = next_chat.record, next_chat.draft


async def _point_to_unfinished_chat(harness: Loris, screen: Screen) -> None:
    """Say so when the last chat of this folder was cut off."""
    for record in (await harness.chats())[:1]:
        try:
            async with harness.open_chat(record, harness.chat_options()) as session:
                status = await session.status()
        except HarnessError:
            return  # Open in another terminal, so not cut off.

        if status.phase is not ChatPhase.READY:
            screen.show_note(f"Your last chat did not finish: {record.title}\n/chats 1 opens it.")
