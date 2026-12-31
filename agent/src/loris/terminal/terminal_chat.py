"""One open chat in the terminal: its messages, turns and approvals, until the user leaves it.

Contract
--------
``TerminalChat(session, harness, screen, user_input)`` and ``async run(draft) -> NextChat``, which
takes messages until the user goes to another chat or leaves. ``draft`` starts in the input line.

How a chat goes on:
- a message starts a turn, and the turn is followed to its end, asking for approvals on the way;
- Ctrl+C stops the work and asks for the next message. The chat then stands where it was
  stopped: an empty line goes on from there, and a new message does something else instead;
- an error of the model, the network or a cap is shown, and leaves the chat in the same state;
- Ctrl+C at an approval leaves the call undecided: nothing runs, and an empty line asks again;
- Shift+Tab at the message prompt goes to the next approval mode;
- Ctrl+C twice at the message prompt, or Ctrl+D anywhere, leaves.

This module does NOT draw (``screen.py``), read keys (``user_input.py``) or store anything
(``ChatSession`` does, at every step).
"""

from collections.abc import AsyncIterator, Sequence

from prompt_toolkit.formatted_text import StyleAndTextTuples

from base_harness.errors import HarnessError
from loris.application import Loris
from loris.chats import ApprovalNeeded, ChatPhase, ChatSession, ChatUpdate
from loris.conversation import ApprovalDecision, ApprovalRequest
from loris.terminal.command_names import parse_command
from loris.terminal.context_bar import context_bar
from loris.terminal.interrupts import Interrupted, run_interruptible
from loris.terminal.mode_line import mode_line, next_mode
from loris.terminal.next_step import Leave, NextChat, Say
from loris.terminal.screen import Screen
from loris.terminal.slash_commands import SlashCommands
from loris.terminal.user_input import UserInput

_WAITING_NOTES = {
    ChatPhase.CUT_OFF: "Stopped. Enter goes on from here, or type something else to do.",
    ChatPhase.AWAITING_APPROVAL: "A call waits for approval. Enter shows it, or type a message.",
}


class TerminalChat:
    """One open chat."""

    def __init__(
        self, session: ChatSession, harness: Loris, screen: Screen, user_input: UserInput
    ) -> None:
        self._session = session
        self._screen = screen
        self._user_input = user_input
        self._commands = SlashCommands(
            session, harness=harness, screen=screen, user_input=user_input
        )
        self._context_tokens = 0

    async def run(self, draft: str) -> NextChat:
        """Take messages until the user goes to another chat or leaves."""
        if turns := await self._session.turns():
            self._screen.show_turn(turns[-1])

        self._context_tokens = (await self._session.status()).context_tokens
        self._begin_response()  # What the screen still has is from another chat.
        wants_to_leave = False

        while True:
            await self._show_waiting_note()

            try:
                text = await self._user_input.read_message(
                    draft,
                    status_line=self._status_line,
                    on_shift_tab=self._go_to_next_mode,
                )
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
                if next_chat := await self._act_on(text):
                    return next_chat
            except EOFError:
                return Leave()
            except (Interrupted, KeyboardInterrupt):
                self._screen.response.pause("stopped")
            except HarnessError as error:
                self._screen.response.pause("stopped")
                self._screen.show_error(error)

    async def _act_on(self, text: str) -> NextChat | None:
        """Do what the user typed: a command, a message, or nothing, which goes on."""
        if command := parse_command(text):
            next_step = await self._commands.run(*command)

            if not isinstance(next_step, Say):
                return next_step

            text = next_step.text

        if text:
            self._begin_response()
            await self._work(self._session.send(text))
        else:
            await self._go_on()

        return None

    def _go_to_next_mode(self) -> None:
        """Change what needs approval."""
        options = self._session.options
        options.approval_mode = next_mode(options.approval_mode)

    def _status_line(self) -> StyleAndTextTuples:
        """Return the line under the prompt."""
        options = self._session.options
        bar = context_bar(self._context_tokens, options.compact_at_tokens)

        return mode_line(options.approval_mode, bar)

    # ---- A turn ----

    def _begin_response(self) -> None:
        """Get the screen ready for a new response."""
        self._screen.response.begin(
            context_tokens=self._context_tokens,
            context_limit=self._session.options.compact_at_tokens,
        )

    async def _show_waiting_note(self) -> None:
        """Say what an empty line would do, when it does anything."""
        status = await self._session.status()
        self._context_tokens = status.context_tokens

        if status.phase in _WAITING_NOTES:
            self._screen.show_note(_WAITING_NOTES[status.phase])

    async def _go_on(self) -> None:
        """Go on with a turn that was stopped, if there is one."""
        status = await self._session.status()

        if status.phase is ChatPhase.AWAITING_APPROVAL:
            await self._work(await self._ask(status.approval_requests))
        elif status.phase is ChatPhase.CUT_OFF:
            self._begin_response()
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
                self._screen.response.show_update(last)

            return last

        with self._screen.response.working():
            last = await run_interruptible(show_all())

        if not isinstance(last, ApprovalNeeded):
            return None

        self._screen.response.pause("waiting")
        return last

    async def _ask(self, requests: Sequence[ApprovalRequest]) -> AsyncIterator[ChatUpdate]:
        """Ask about each call, and return the turn that goes on with the answers."""
        decisions: dict[str, ApprovalDecision] = {}
        allowed_commands: list[str] = []

        for position, request in enumerate(requests, start=1):
            self._screen.show_request(request, position=position, total=len(requests))
            is_command_call = request["tool_name"] == "bash"
            decision = await self._user_input.read_decision(can_allow_always=is_command_call)

            decisions[request["question_identifier"]] = ApprovalDecision(
                approved=decision.is_approved, feedback=decision.feedback
            )

            if decision.is_always and not isinstance(request["arguments"], str):
                allowed_commands.append(str(request["arguments"]["command"]))

        return self._session.answer(decisions, allowed_commands=allowed_commands)
