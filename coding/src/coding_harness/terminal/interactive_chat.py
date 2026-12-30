"""The chat a person has in the terminal, from the first prompt until they leave.

Contract
--------
``async chat_in_terminal(harness, *, screen, user_input, approval_mode)``: starts a new chat and
returns when the user leaves. The approval mode stays when they go to another chat.

How a chat goes on:
- a message starts a turn, and the turn is followed to its end, asking for approvals on the way;
- Ctrl+C stops the work and asks for the next message. The chat then stands where it was
  stopped: an empty line goes on from there, and a new message does something else instead;
- an error of the model, the network or a cap is shown, and leaves the chat in the same state;
- Ctrl+C at an approval leaves the call undecided: nothing runs, and an empty line asks again;
- Ctrl+C twice at the message prompt, or Ctrl+D anywhere, leaves.

This module does NOT draw (``screen.py``), read keys (``user_input.py``) or store anything
(``ChatSession`` does, at every step).
"""

from collections.abc import AsyncIterator, Sequence

from base_harness.errors import HarnessError
from coding_harness.application import CodingHarness
from coding_harness.chats import ApprovalNeeded, ChatPhase, ChatRecord, ChatSession, ChatUpdate
from coding_harness.conversation import ApprovalDecision, ApprovalMode, ApprovalRequest
from coding_harness.terminal.interrupts import Interrupted, run_interruptible
from coding_harness.terminal.screen import Screen
from coding_harness.terminal.slash_commands import (
    Leave,
    NextChat,
    SlashCommands,
    is_command,
)
from coding_harness.terminal.user_input import UserInput

_WAITING_NOTES = {
    ChatPhase.CUT_OFF: "Stopped. Enter goes on from here, or type something else to do.",
    ChatPhase.AWAITING_APPROVAL: "A call waits for approval. Enter shows it, or type a message.",
}


async def chat_in_terminal(
    harness: CodingHarness, *, screen: Screen, user_input: UserInput, approval_mode: ApprovalMode
) -> None:
    """Chat until the user leaves."""
    screen.show_note(
        f"{harness.settings.main_model.model_identifier}, approval mode {approval_mode}, "
        f"{harness.dependencies.workspace.root}\n/help lists the commands."
    )
    await _point_to_unfinished_chat(harness, screen)

    current: ChatRecord | None = None
    target: ChatRecord | None = None
    draft = ""

    while True:
        try:
            async with harness.open_chat(target, approval_mode=approval_mode) as session:
                terminal_chat = _TerminalChat(session, harness, screen, user_input)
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


async def _point_to_unfinished_chat(harness: CodingHarness, screen: Screen) -> None:
    """Say so when the last chat of this folder was cut off."""
    for record in (await harness.chats())[:1]:
        try:
            async with harness.open_chat(record, approval_mode="ask") as session:
                status = await session.status()
        except HarnessError:
            return  # Open in another terminal, so not cut off.

        if status.phase is not ChatPhase.READY:
            screen.show_note(f"Your last chat did not finish: {record.title}\n/chats 1 opens it.")


class _TerminalChat:
    """One open chat."""

    def __init__(
        self, session: ChatSession, harness: CodingHarness, screen: Screen, user_input: UserInput
    ) -> None:
        self._session = session
        self._screen = screen
        self._user_input = user_input
        self._commands = SlashCommands(session, harness=harness, screen=screen)

    async def run(self, draft: str) -> NextChat:
        """Take messages until the user goes to another chat or leaves."""
        if turns := await self._session.turns():
            self._screen.show_turn(turns[-1])

        wants_to_leave = False

        while True:
            await self._show_waiting_note()

            try:
                text = await self._user_input.read_message(draft)
            except EOFError:
                return Leave()
            except KeyboardInterrupt:
                if wants_to_leave:
                    return Leave()

                wants_to_leave, draft = True, ""
                self._screen.show_note("Ctrl+C again leaves.")
                continue

            wants_to_leave, draft = False, ""

            try:
                if is_command(text):
                    if next_chat := await self._commands.run(text):
                        return next_chat
                elif text:
                    await self._work(self._session.send(text))
                else:
                    await self._go_on()
            except EOFError:
                return Leave()
            except (Interrupted, KeyboardInterrupt):
                self._screen.finish_text()
            except HarnessError as error:
                self._screen.finish_text()
                self._screen.show_error(error)

    # ---- A turn ----

    async def _show_waiting_note(self) -> None:
        """Say what an empty line would do, when it does anything."""
        phase = (await self._session.status()).phase

        if phase in _WAITING_NOTES:
            self._screen.show_note(_WAITING_NOTES[phase])

    async def _go_on(self) -> None:
        """Go on with a turn that was stopped, if there is one."""
        status = await self._session.status()

        if status.phase is ChatPhase.AWAITING_APPROVAL:
            await self._work(await self._ask(status.approval_requests))
        elif status.phase is ChatPhase.CUT_OFF:
            await self._work(self._session.continue_turn())

    async def _work(self, updates: AsyncIterator[ChatUpdate]) -> None:
        """Follow a turn to its end, asking for approval when it stops for that."""
        while needed := await self._follow(updates):
            updates = await self._ask(needed.requests)

    async def _follow(self, updates: AsyncIterator[ChatUpdate]) -> ApprovalNeeded | None:
        """Show the updates; return the last one if the user has to decide."""

        async def show_all() -> ChatUpdate | None:
            last: ChatUpdate | None = None

            async for last in updates:
                self._screen.show_update(last)

            return last

        with self._screen.working():
            last = await run_interruptible(show_all())

        return last if isinstance(last, ApprovalNeeded) else None

    async def _ask(self, requests: Sequence[ApprovalRequest]) -> AsyncIterator[ChatUpdate]:
        """Ask about each call, and return the turn that goes on with the answers."""
        decisions: dict[str, ApprovalDecision] = {}
        allowed_commands: list[str] = []

        for position, request in enumerate(requests, start=1):
            self._screen.show_request(request, position=position, total=len(requests))
            is_command_call = request["tool_name"] == "bash"
            decision = await self._user_input.read_decision(can_allow_always=is_command_call)

            decisions[request["tool_call_identifier"]] = ApprovalDecision(
                approved=decision.is_approved, feedback=decision.feedback
            )

            if decision.is_always and not isinstance(request["arguments"], str):
                allowed_commands.append(str(request["arguments"]["command"]))

        return self._session.answer(decisions, allowed_commands=allowed_commands)
