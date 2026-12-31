"""The interactive program: goes from one chat to the next until the user leaves.

Contract
--------
``async chat_in_terminal(harness, *, screen, user_input, approval_mode)``: starts a new chat and
returns when the user leaves. Every new chat begins with the banner. The approval mode stays when
they go to another chat. A chat that does not open, for example because another terminal has it, is
explained, and the user stays where they were.

When the last chat of this folder was cut off, the user is told how to open it.

This module does NOT run a chat (``terminal_chat.py``), draw (``screen.py``) or read keys
(``user_input.py``).
"""

from base_harness.errors import HarnessError
from loris.application import Loris
from loris.chats import ChatPhase, ChatRecord
from loris.conversation import ApprovalMode
from loris.terminal.screen import Screen
from loris.terminal.slash_commands import Leave
from loris.terminal.terminal_chat import TerminalChat
from loris.terminal.user_input import UserInput


async def chat_in_terminal(
    harness: Loris, *, screen: Screen, user_input: UserInput, approval_mode: ApprovalMode
) -> None:
    """Chat until the user leaves."""
    await _point_to_unfinished_chat(harness, screen)

    current: ChatRecord | None = None
    target: ChatRecord | None = None
    draft = ""

    while True:
        try:
            async with harness.open_chat(target, approval_mode=approval_mode) as session:
                if target is None:
                    screen.show_banner(
                        model=harness.settings.main_model.model_identifier,
                        mode=approval_mode,
                        folder=harness.dependencies.workspace.root,
                    )

                terminal_chat = TerminalChat(session, harness, screen, user_input)
                next_chat = await terminal_chat.run(draft)
                current, approval_mode = session.record, session.approval_mode
        except HarnessError as error:
            # The chat did not open, for example because another terminal has it.
            if target == current:
                raise

            screen.show_error(error)
            target, draft = current, ""
            continue

        if isinstance(next_chat, Leave):
            return

        target, draft = next_chat.record, next_chat.draft


async def _point_to_unfinished_chat(harness: Loris, screen: Screen) -> None:
    """Say so when the last chat of this folder was cut off."""
    for record in (await harness.chats())[:1]:
        try:
            async with harness.open_chat(record, approval_mode="ask") as session:
                status = await session.status()
        except HarnessError:
            return  # Open in another terminal, so not cut off.

        if status.phase is not ChatPhase.READY:
            screen.show_note(f"Your last chat did not finish: {record.title}\n/chats 1 opens it.")
