"""Reads what the user types: messages and approvals.

Contract
--------
``UserInput(*, history_file, commands, input=None, output=None)``. ``commands`` are the names that
are offered once a message starts with ``/``, each with what it does. The last two replace the real
keyboard and screen in tests.
- ``async read_message(draft="", *, status_line, on_shift_tab) -> str``: one message, without the
  space around it, starting from ``draft``. Enter sends it, Alt+Enter adds a line, and several
  pasted lines are one message. The arrow keys bring back earlier messages, which
  ``history_file`` keeps.
  ``status_line()`` is the line under the prompt; Shift+Tab calls ``on_shift_tab()`` and draws it
  again.
- ``async read_decision(*, can_allow_always) -> Decision``: asks until the answer is one of ``y``;
  ``a``, for this call and every later one like it, only when ``can_allow_always``; or ``n``,
  which may be followed by a reason for the model: ``n use make instead``. An approval must be the
  whole line, so a message typed while the model worked cannot become one.
- ``async read_line(question, draft="") -> str``: one short answer, or an empty text after Ctrl+C.
- ``async pick(rows, *, keys, start=0) -> Picked | None``: the menu of ``menu.py``.
- ``Decision``: a frozen, slotted dataclass ``{is_approved, is_always, feedback}``.

Errors: Ctrl+C raises ``KeyboardInterrupt`` and Ctrl+D ``EOFError``, from the first two.

This module does NOT decide what a message means, or show anything but its prompts.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from prompt_toolkit import PromptSession
from prompt_toolkit.completion import WordCompleter
from prompt_toolkit.filters import has_completions
from prompt_toolkit.formatted_text import StyleAndTextTuples
from prompt_toolkit.history import FileHistory
from prompt_toolkit.input import Input
from prompt_toolkit.key_binding import KeyBindings, KeyPressEvent
from prompt_toolkit.output import Output

from loris.terminal.menu import Picked, pick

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
        commands: Mapping[str, str],
        input: Input | None = None,  # noqa: A002  # prompt_toolkit's own name
        output: Output | None = None,
    ) -> None:
        self._messages: PromptSession[str] = PromptSession(
            history=FileHistory(str(history_file)),
            completer=WordCompleter(list(commands), meta_dict=dict(commands), sentence=True),
            complete_while_typing=True,
            input=input,
            output=output,
        )
        self._answers: PromptSession[str] = PromptSession(input=input, output=output)
        self._input = input
        self._output = output

    async def read_message(
        self,
        draft: str = "",
        *,
        status_line: Callable[[], StyleAndTextTuples],
        on_shift_tab: Callable[[], None],
    ) -> str:
        """Return the next message."""
        text = await self._messages.prompt_async(
            _MESSAGE_PROMPT,
            default=draft,
            bottom_toolbar=status_line,
            key_bindings=_message_keys(on_shift_tab),
        )

        return text.strip()

    async def read_decision(self, *, can_allow_always: bool) -> Decision:
        """Return the user's answer about a call."""
        always = "  a = always this command" if can_allow_always else ""
        prompt = f"  Allow it?  y = yes{always}  n = no (n and a reason tells it why): "

        while True:
            answer = (await self._answers.prompt_async(prompt)).strip()
            first_word, _, reason = answer.partition(" ")

            if answer.lower() in ("y", "yes"):
                return Decision(is_approved=True)

            if answer.lower() in ("a", "always") and can_allow_always:
                return Decision(is_approved=True, is_always=True)

            if first_word.lower() in ("n", "no"):
                return Decision(is_approved=False, feedback=reason.strip())

    async def read_line(self, question: str, draft: str = "") -> str:
        """Return a short answer."""
        try:
            return (await self._answers.prompt_async(question, default=draft)).strip()
        except (KeyboardInterrupt, EOFError):
            return ""

    async def pick(
        self, rows: Sequence[str], *, keys: Mapping[str, str], start: int = 0
    ) -> Picked | None:
        """Return the row that the user picks from a menu."""
        return await pick(rows, keys=keys, start=start, input=self._input, output=self._output)


def _message_keys(on_shift_tab: Callable[[], None]) -> KeyBindings:
    """Return the keys with a meaning of their own in a message."""
    bindings = KeyBindings()

    @bindings.add("escape", "enter")
    def add_line(event: KeyPressEvent) -> None:
        event.current_buffer.insert_text("\n")

    # While completions are shown, the key goes back through them.
    @bindings.add("s-tab", filter=~has_completions)
    def change_mode(event: KeyPressEvent) -> None:
        on_shift_tab()
        event.app.invalidate()

    return bindings
