"""The line under a response, while it is made and after: what it took, and the context bar.

Contract
--------
``summary_line(trace, look, *, seconds, cost, context_tokens, context_limit) -> Text``, for example
``18.0s · 3 agent turns · 2 tool calls · 1 subagent · $0.0121 · context ███░░░░░░░ 28%``.
- The counts cover every agent. What is zero is left out, the cost of a local model too.

This module does NOT measure anything (``trace_recorder.py`` and ``response_view.py`` do).
"""

from rich.text import Text

from loris.terminal.context_bar import context_bar
from loris.terminal.look import Look
from loris.terminal.trace import Trace


def summary_line(
    trace: Trace,
    look: Look,
    *,
    seconds: float,
    cost: float,
    context_tokens: int,
    context_limit: int | None,
) -> Text:
    """Return what the response took."""
    counts = trace.counts()
    parts = [
        f"{seconds:.1f}s",
        _count(counts.turns, "agent turn"),
        _count(counts.tool_calls, "tool call"),
        _count(counts.subagents, "subagent"),
        f"${cost:.4f}" if cost else "",
    ]
    line = Text(" · ".join(part for part in parts if part) + " · ", "dim")

    for text, colour in context_bar(context_tokens, context_limit, look):
        line.append(text, colour)

    return line


def _count(number: int, name: str) -> str:
    """Return "2 tool calls", or an empty text for none."""
    return f"{number} {name}{'s' if number != 1 else ''}" if number else ""
