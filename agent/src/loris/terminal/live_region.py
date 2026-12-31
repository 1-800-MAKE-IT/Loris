"""The part of the window that still changes while a response is made, at the bottom.

Contract
--------
``live_region(console, trace, *, text, summary, now) -> RenderableType``, from top to bottom:
- the end of ``text``, the Markdown block that is being written, as much as fits;
- every step that runs, of every agent, with a spinner and its clock;
- ``summary``: what the response took so far.

It is always lower than the window, because Rich cannot redraw what has scrolled away.

This module does NOT draw what is final or refresh itself (``response_view.py`` does).
"""

from typing import Final

from rich.console import Console, Group, RenderableType
from rich.segment import Segment, Segments
from rich.spinner import Spinner
from rich.text import Text

from loris.terminal import look
from loris.terminal.markdown_blocks import FENCES, terminal_markdown
from loris.terminal.tool_text import printable
from loris.terminal.trace import Trace
from loris.terminal.trace_view import running_line

_FRAMES_PER_SECOND: Final = 10


def live_region(
    console: Console, trace: Trace, *, text: str, summary: Text, now: float
) -> RenderableType:
    """Return the text being written, the steps that run and the summary so far."""
    frames = Spinner(look.SPINNER).frames
    frame = frames[int(now * _FRAMES_PER_SECOND) % len(frames)]
    running = [
        running_line(step, width=console.width, now=now, frame=frame)
        for step in trace.all_steps()
        if step.outcome == "running"
    ]
    summary.truncate(console.width, overflow="ellipsis")
    room = max(console.height - len(running) - 3, 1)

    return Group(_last_lines(text, room, console), *running, summary)


def _last_lines(text: str, height: int, console: Console) -> RenderableType:
    """Return the last lines of the Markdown ``text``, without rendering all of a long one."""
    if not text.strip():
        return Text("", end="")

    lines = text.splitlines()

    if len(lines) > height:
        # A cut code block needs its first line, or the rest would be read as text.
        lines = [*lines[:1], *lines[-height:]] if lines[0].startswith(FENCES) else lines[-height:]

    end = "\n".join(lines)
    shown = console.render_lines(terminal_markdown(printable(end)), pad=False)

    return Segments(segment for line in shown[-height:] for segment in [*line, Segment.line()])
