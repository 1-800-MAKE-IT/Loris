"""Shows a response while it is made: streaming text, every step of every agent, and the clock.

Contract
--------
``ResponseView(console, recorder)``. It watches the ``TraceRecorder``.
- ``begin(*, context_tokens, context_limit)``: a new response starts, in a context this full. An
  answer to an approval goes on with the old one.
- ``working()``: a context manager around each stretch of work, with the live region at the bottom
  of the window. The region is gone while the user is asked something.
- ``show_update(update)``: one ``ChatUpdate`` of the main agent.
- ``pause(outcome)``: the response stops here, ``waiting`` for the user or ``stopped``.
- ``show_trace()``: the whole trace of the last response again; ``False`` when there is none.
- ``was_shown(request)``: a question showed this call already, so its change is not shown again.

What is final is printed once, above the region: each finished block of the reply as Markdown, and
each step when it ends. Only what still changes is in the region: the block being written and the
steps that run. So the region stays small however long the work is.

A turn is printed when the next step starts or ends, and not at once. The text of the main agent
arrives a moment later than the event that ends its turn, and only the verdict after the turn of a
reviewer says that it was a review.

Safety: every text goes through ``printable`` and is never read as Rich markup.

This module does NOT draw a step (``trace_view.py``) or read input.
"""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Final, Literal

from rich.console import Console, RenderableType
from rich.live import Live
from rich.padding import Padding
from rich.text import Text

from loris.chats import ChatUpdate, Compacted, TurnFinished
from loris.conversation import ApprovalRequest, TextPiece, ToolFinished
from loris.terminal.live_region import live_region
from loris.terminal.markdown_blocks import MarkdownBlocks, terminal_markdown
from loris.terminal.summary_line import summary_line
from loris.terminal.tool_text import printable
from loris.terminal.trace import TraceStep
from loris.terminal.trace_recorder import TraceRecorder
from loris.terminal.trace_view import (
    details_of,
    step_line,
    subagent_line,
    trace_lines,
)

_REDRAWS_PER_SECOND: Final = 10


class ResponseView:
    """The part of the terminal that shows a response."""

    def __init__(self, console: Console, recorder: TraceRecorder) -> None:
        self._console = console
        self._recorder = recorder
        self._blocks = MarkdownBlocks()
        self._finished_turn: TraceStep | None = None
        self._seconds = 0.0  # Of the stretches of work that are over.
        self._started_at = 0.0
        self._shown_requests: set[str] = set()
        self._context_tokens = 0
        self._context_limit: int | None = None
        recorder.watch(self._show_step)

    # ---- The course of a response ----

    def begin(self, *, context_tokens: int, context_limit: int | None) -> None:
        """Start a new response."""
        self._recorder.begin()
        self._seconds = 0.0
        self._context_tokens, self._context_limit = context_tokens, context_limit

    @contextmanager
    def working(self) -> Iterator[None]:
        """Show what runs, until this stretch of work is over."""
        self._started_at = time.time()

        with Live(
            console=self._console,
            get_renderable=self._what_changes,
            refresh_per_second=_REDRAWS_PER_SECOND,
            transient=True,
        ):
            yield

        self._seconds += time.time() - self._started_at

    def show_update(self, update: ChatUpdate) -> None:
        """Show one update of the main agent."""
        if isinstance(update, TextPiece):
            self._show_markdown(self._blocks.add(update.text))
            return

        self._finish_turn()

        match update:
            case ToolFinished():
                self._show_details(update)
            case Compacted(context_tokens):
                note = f"Conversation shortened to about {context_tokens:,} tokens."
                self._console.print(Text(note, "dim"))
                self._context_tokens = context_tokens
            case TurnFinished():
                self._context_tokens = update.context_tokens
                self._console.print(Text())
                self._console.print(self._summary(cost=update.estimated_cost))

    def pause(self, outcome: Literal["waiting", "stopped"]) -> None:
        """Close what is open."""
        self._recorder.pause(outcome, now=time.time())
        self._finish_turn()

    def was_shown(self, request: ApprovalRequest) -> None:
        """Remember a call that the user was asked about."""
        self._shown_requests.add(request["tool_call_identifier"])

    def show_trace(self) -> bool:
        """Show the last trace from start to end; return whether there was one."""
        for line in trace_lines(self._recorder.trace, width=self._console.width):
            self._console.print(line)

        return bool(self._recorder.trace.steps)

    # ---- What is final ----

    def _show_step(self, step: TraceStep) -> None:
        """Print a step when it is due (called when one starts or ends)."""
        width = self._console.width

        if step.kind == "turn" and step.outcome != "running":
            self._finished_turn = step

            if step.tokens and len(step.agent_path) == 1:
                self._context_tokens = sum(step.tokens)

            return

        is_verdict = step is self._finished_turn
        self._finish_turn()

        if is_verdict:
            return

        if step.outcome != "running":
            self._console.print(step_line(step, width=width))
        elif step.subagent:
            self._console.print(subagent_line(step, width=width))

    def _finish_turn(self) -> None:
        """Print the end of the main agent's text, and then the last turn."""
        self._show_markdown(self._blocks.rest())
        step, self._finished_turn = self._finished_turn, None

        if step is not None:
            self._console.print(step_line(step, width=self._console.width))

    def _show_markdown(self, text: str) -> None:
        """Print finished Markdown, if there is any."""
        if text.strip():
            self._console.print()
            self._console.print(terminal_markdown(printable(text)))

    def _show_details(self, finished: ToolFinished) -> None:
        """Print what a line cannot say: the end of a failure, or the change of an edit."""
        was_asked = finished.call.tool_call_identifier in self._shown_requests

        if details := details_of(finished, shows_change=not was_asked):
            self._console.print(Padding(details, (0, 0, 0, 2)))

    # ---- What still changes ----

    def _what_changes(self) -> RenderableType:
        """Return the live region as it is now."""
        return live_region(
            self._console,
            self._recorder.trace,
            text=self._blocks.unfinished,
            summary=self._summary(cost=0.0),  # Known only at the end.
            now=time.time(),
        )

    def _summary(self, *, cost: float) -> Text:
        """Return what the response took so far."""
        return summary_line(
            self._recorder.trace,
            seconds=self._seconds + time.time() - self._started_at,
            cost=cost,
            context_tokens=self._context_tokens,
            context_limit=self._context_limit,
        )
