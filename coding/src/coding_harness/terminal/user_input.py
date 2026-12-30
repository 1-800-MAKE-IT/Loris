"""Reads what the user types: messages and approvals.

Contract
--------
``UserInput(*, history_file, command_names, input=None, output=None)``. The last two replace the
real keyboard and screen in tests.
- ``async read_message(draft="") -> str``: one message, without the space around it, starting from
  ``draft``. Enter sends it, Alt+Enter adds a line, and several pasted lines are one message. The
  arrow keys bring back earlier messages, which ``history_file`` keeps. Tab completes a command.
- ``async read_decision(*, can_allow_always) -> Decision``: asks until the answer is one of ``y``;
  ``a``, for this call and every later one like it, only when ``can_allow_always``; or ``n``,
  which may be followed by a reason for the model: ``n use make instead``. An approval must be the
  whole line, so a message typed while the model worked cannot become one.
- ``Decision``: a frozen, slotted dataclass ``{is_approved, is_always, feedback}``.

Errors: Ctrl+C raises ``KeyboardInterrupt`` and Ctrl+D ``EOFError``, from both.

This module does NOT decide what a message means, or show anything but its prompts.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from prompt_toolkit import PromptSession
from prompt_toolkit.completion import WordCompleter
from prompt_toolkit.history import FileHistory
from prompt_toolkit.input import Input
from prompt_toolkit.key_binding import KeyBindings, KeyPressEvent
from prompt_toolkit.output import Output

_MESSAGE_PROMPT: Final = "\n> "


@dataclass(frozen=True, slots=True)
class Decision:
    """The user's answer about one tool call."""

    is_approved: bool
    is_always: bool = False
    feedback: str = ""


class UserInput:
    """The keyboard."""

    def __init__(
        self,
        *,
        history_file: Path,
        command_names: Sequence[str],
        input: Input | None = None,  # noqa: A002  # prompt_toolkit's own name
        output: Output | None = None,
    ) -> None:
        self._messages: PromptSession[str] = PromptSession(
            history=FileHistory(str(history_file)),
            completer=WordCompleter(list(command_names), sentence=True),
            complete_while_typing=False,
            key_bindings=_line_break_on_alt_enter(),
            input=input,
            output=output,
        )
        self._decisions: PromptSession[str] = PromptSession(input=input, output=output)

    async def read_message(self, draft: str = "") -> str:
        """Return the next message."""
        return (await self._messages.prompt_async(_MESSAGE_PROMPT, default=draft)).strip()

    async def read_decision(self, *, can_allow_always: bool) -> Decision:
        """Return the user's answer about a call."""
        always = "  a = always this command" if can_allow_always else ""
        prompt = f"  Allow it?  y = yes{always}  n = no (n and a reason tells it why): "

        while True:
            answer = (await self._decisions.prompt_async(prompt)).strip()
            first_word, _, reason = answer.partition(" ")

            if answer.lower() in ("y", "yes"):
                return Decision(is_approved=True)

            if answer.lower() in ("a", "always") and can_allow_always:
                return Decision(is_approved=True, is_always=True)

            if first_word.lower() in ("n", "no"):
                return Decision(is_approved=False, feedback=reason.strip())


def _line_break_on_alt_enter() -> KeyBindings:
    """Return the key binding for a message of several lines."""
    bindings = KeyBindings()

    @bindings.add("escape", "enter")
    def add_line(event: KeyPressEvent) -> None:
        event.current_buffer.insert_text("\n")

    return bindings
