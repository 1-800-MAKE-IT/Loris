"""Shows a chat in the terminal.

Contract
--------
``Screen(console, recorder, look)``:
- ``look``: its marks and colours;
- ``response``: the ``ResponseView``, which shows a response while it is made;
- ``show_banner(model, mode, folder)``: the greeting of a new chat;
- ``show_request(request, position, total)``: all of a call that needs approval;
- ``show_turn(turn)``: a stored turn; ``show_table(rows)``; ``show_note(text)``;
  ``show_error(error)``: its message and hint.

Safety: every text that a model, a file or a command wrote goes through ``printable`` and is
never read as Rich markup, so it cannot control the terminal.

This module does NOT read input or know what a turn does.
"""

from collections.abc import Iterable, Sequence

from rich.console import Console
from rich.padding import Padding
from rich.table import Table
from rich.text import Text

from base_harness.errors import HarnessError
from base_harness.types import text_of_message, tool_calls_in_message
from loris.chats.chat_history import Turn
from loris.conversation import ApprovalRequest
from loris.terminal.banner import banner
from loris.terminal.look import Look
from loris.terminal.markdown_blocks import terminal_markdown
from loris.terminal.response_view import ResponseView
from loris.terminal.tool_text import (
    change_lines,
    coloured_changes,
    printable,
    tool_call_line,
)
from loris.terminal.trace_recorder import TraceRecorder


class Screen:
    """The terminal, as something to show a chat on."""

    def __init__(self, console: Console, recorder: TraceRecorder, look: Look) -> None:
        self._console = console
        self.look = look
        self.response = ResponseView(console, recorder, look)

    def show_banner(self, *, model: str, mode: str, folder: str) -> None:
        """Greet the user at the start of a new chat."""
        width = self._console.width
        self._console.print(banner(model=model, mode=mode, folder=folder, width=width))

    def show_request(self, request: ApprovalRequest, *, position: int, total: int) -> None:
        """Show all of a call that needs approval, and why it does."""
        self.response.was_shown(request)
        asking = f"{request['agent_name']}: " if request["agent_name"] else ""
        number = f" ({position} of {total})" if total > 1 else ""
        title = f"{asking}{request['tool_name']} {printable(request['reason'])}{number}"
        arguments = request["arguments"]
        changes = change_lines(request["tool_name"], arguments)

        self._console.print()
        self._console.print(Text(title, "bold yellow"))

        if not isinstance(arguments, str):
            for name, value in arguments.items():
                if not changes or name in ("path", "replace_all"):
                    self._print_indented(Text(f"{name}: {printable(str(value))}"))

        self._print_indented(coloured_changes(changes))

    # ---- Everything else ----

    def show_turn(self, turn: Turn) -> None:
        """Show a stored turn from start to end."""
        for entry in turn.entries:
            text = text_of_message(entry["message"])

            if entry["origin"] == "user":
                self._console.print(Text(f"\n> {printable(text)}", "bold"))
            elif entry["origin"] == "model":
                if text.strip():
                    self._console.print(Text())
                    self._console.print(terminal_markdown(printable(text)))

                for call in tool_calls_in_message(entry["message"]):
                    icon = self.look.tools.get(call.tool_name, self.look.other_tool)
                    self._console.print(Text(f"{icon} {tool_call_line(call)}"))

    def show_table(self, rows: Iterable[Sequence[str]]) -> None:
        """Show rows in columns."""
        table = Table.grid(padding=(0, 2))

        for row in rows:
            table.add_row(*(Text(printable(cell)) for cell in row))

        self._console.print(table)

    def show_note(self, text: str) -> None:
        """Show a line of the program itself."""
        self._console.print(Text(printable(text), "dim"))

    def show_error(self, error: HarnessError) -> None:
        """Show an error the user can act on."""
        self._console.print(Text(f"Error: {printable(error.message)}", "red"))

        if error.hint:
            self.show_note(f"Hint: {error.hint}")

    # ---- Pieces ----

    def _print_indented(self, text: Text) -> None:
        """Print ``text`` two columns in, if there is any."""
        if text:
            self._console.print(Padding(text, (0, 0, 0, 2)))
