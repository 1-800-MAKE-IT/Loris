"""Shows a chat in the terminal.

Contract
--------
``Screen(console: rich.console.Console)``:
- ``working()``: a context manager with a spinner that says what is running and for how long;
- ``show_update(update)``: one ``ChatUpdate``. A reply appears block by block, as Markdown; a tool
  call as one line when it is done, with the end of what it said if it failed, or the change if it
  edited a file and nobody was asked;
- ``finish_text()``: shows the text that is still held back, for a turn that was stopped;
- ``show_request(request, position, total)``: all of a call that needs approval;
- ``show_turn(turn)``: a stored turn; ``show_table(rows)``; ``show_note(text)``;
  ``show_error(error)``: its message and hint.

Safety: every text that a model, a file or a command wrote goes through ``printable`` and is
never read as Rich markup, so it cannot control the terminal.

This module does NOT read input or know what a turn does.
"""

from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from typing import Final

from rich.console import Console
from rich.padding import Padding
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table
from rich.text import Text

from base_harness.errors import HarnessError
from base_harness.types import text_of_message, tool_calls_in_message
from loris.chats import (
    ApprovalNeeded,
    ChatUpdate,
    Compacted,
    TurnFinished,
)
from loris.chats.chat_history import Turn
from loris.conversation import ApprovalRequest, TextPiece, ToolFinished, ToolStarted
from loris.terminal.markdown_blocks import MarkdownBlocks, terminal_markdown
from loris.terminal.tool_text import change_lines, has_failed, printable, tool_call_line

_THINKING: Final = "Working"
_SHOWN_FAILURE_LINES: Final = 5
_SHOWN_CHANGE_LINES: Final = 30


class Screen:
    """The terminal, as something to show a chat on."""

    def __init__(self, console: Console) -> None:
        self._console = console
        self._blocks = MarkdownBlocks()
        self._shown_requests: set[str] = set()
        self._progress = Progress(
            SpinnerColumn(),
            TextColumn("{task.description}", markup=False, style="dim"),
            TimeElapsedColumn(),
            console=console,
            transient=True,
        )
        self._activity = self._progress.add_task(_THINKING, total=None)

    # ---- A turn ----

    @contextmanager
    def working(self) -> Iterator[None]:
        """Show a spinner while something runs."""
        self._set_activity(_THINKING)

        with self._progress:
            yield

    def show_update(self, update: ChatUpdate) -> None:
        """Show one update of a running turn."""
        if not isinstance(update, TextPiece):
            self.finish_text()

        match update:
            case TextPiece(text):
                self._show_markdown(self._blocks.add(text))
            case ToolStarted(call):
                self._set_activity(tool_call_line(call))
            case ToolFinished():
                self._show_finished_tool(update)
                self._set_activity(_THINKING)
            case Compacted(context_tokens):
                self.show_note(f"Conversation shortened to about {context_tokens:,} tokens.")
            case TurnFinished(estimated_cost, model_calls, context_tokens):
                calls = "1 model call" if model_calls == 1 else f"{model_calls} model calls"
                self.show_note(f"${estimated_cost:.4f}, {calls}, context {context_tokens:,} tokens")
            case ApprovalNeeded():
                pass  # show_request shows each request when it is asked.

    def finish_text(self) -> None:
        """Show the text that is still held back."""
        self._show_markdown(self._blocks.rest())

    def show_request(self, request: ApprovalRequest, *, position: int, total: int) -> None:
        """Show all of a call that needs approval, and why it does."""
        self._shown_requests.add(request["tool_call_identifier"])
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

        self._print_indented(_coloured(changes))

    # ---- Everything else ----

    def show_turn(self, turn: Turn) -> None:
        """Show a stored turn from start to end."""
        for entry in turn.entries:
            text = text_of_message(entry["message"])

            if entry["origin"] == "user":
                self._console.print(Text(f"\n> {printable(text)}", "bold"))
            elif entry["origin"] == "model":
                self._show_markdown(text)

                for call in tool_calls_in_message(entry["message"]):
                    self._console.print(Text(f"● {tool_call_line(call)}"))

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

    def _set_activity(self, description: str) -> None:
        """Say what is running, from now."""
        self._progress.reset(self._activity, description=description)

    def _show_markdown(self, text: str) -> None:
        """Show finished Markdown, if there is any."""
        if text.strip():
            self._console.print()
            self._console.print(terminal_markdown(printable(text)))

    def _show_finished_tool(self, finished: ToolFinished) -> None:
        """Show a tool call that is done."""
        is_failure = has_failed(finished)
        mark, style = ("✗", "red") if is_failure else ("✓", "green")

        self._console.print(
            Text.assemble(
                f"● {tool_call_line(finished.call)}  ",
                (f"{mark} {finished.duration_seconds:.1f}s", style),
            )
        )

        if is_failure:
            lines = printable(finished.content).splitlines()[-_SHOWN_FAILURE_LINES:]
            self._print_indented(Text("\n".join(lines), "dim"))
        elif finished.call.tool_call_identifier not in self._shown_requests:
            changes = change_lines(finished.call.tool_name, finished.call.arguments)
            self._print_indented(_coloured(changes[:_SHOWN_CHANGE_LINES]))

            if len(changes) > _SHOWN_CHANGE_LINES:
                self.show_note(f"  ... {len(changes) - _SHOWN_CHANGE_LINES} more lines")

    def _print_indented(self, text: Text) -> None:
        """Print ``text`` two columns in, if there is any."""
        if text:
            self._console.print(Padding(text, (0, 0, 0, 2)))


def _coloured(changes: Sequence[str]) -> Text:
    """Return the lines of a diff in colour."""
    styles = {"+": "green", "-": "red"}
    lines = [Text(line, styles.get(line[:1], "")) for line in changes]

    return Text("\n").join(lines)
