"""Draws steps of a trace as lines of text.

Contract
--------
All are pure. The lines are ``rich.text.Text``, at most ``width`` cells wide:
- ``step_line(step, look, *, width)``: a step that has ended. For the main agent it starts at the
  left; for a subagent it follows a guide in that agent's colour;
- ``subagent_line(step, look, *, width)``: the call that starts a subagent, drawn when it starts,
  above the subagent's own steps. Their ``step_line`` then closes the branch;
- ``running_line(step, look, *, width, now, frame)``: a step that runs, with a spinner frame and a
  clock;
- ``details_of(finished, *, shows_change) -> Text``: several lines below a step: the end of what a
  failed call said, or the change that an edit made; empty for the rest;
- ``trace_lines(trace, look, *, width) -> list[Text]``: everything again, for ``/trace``.

Example, in the colours of the agents::

    ◈ worker  Fix add in sums.py
    │ ◆ 2.4s  1,020 → 60
    │ ✎ edit_file  sums.py  +1 -1  ✓ 0.1s
    ╰ ✓ 14.2s

Everything that a model, a file or a command wrote goes through ``printable``.

This module does NOT print or know when a line is due (``response_view.py`` does).
"""

from typing import Final

from rich.text import Text

from loris.conversation import ToolFinished
from loris.terminal.look import OUTCOME_STYLES, Look, agent_style
from loris.terminal.tool_text import (
    change_lines,
    coloured_changes,
    has_failed,
    main_argument,
    printable,
)
from loris.terminal.trace import Trace, TraceStep

_SHOWN_FAILURE_LINES: Final = 5
_SHOWN_CHANGE_LINES: Final = 30


# ---- One step ----


def step_line(step: TraceStep, look: Look, *, width: int) -> Text:
    """Return the line of a step that has ended."""
    outcome = Text(f"{look.outcomes[step.outcome]} ", OUTCOME_STYLES[step.outcome])
    time = Text(f"{step.seconds:.1f}s", "dim")

    if step.subagent:
        guide = _guide(step.agent_path, look)
        end = Text(look.guide_end, agent_style(step.subagent))

        return Text.assemble(guide, end, outcome, time)

    if step.kind == "turn" and step.tokens is not None:
        read, written = step.tokens
        ending = Text.assemble("  ", time, (f"  {read:,} {look.arrow} {written:,} tokens", "dim"))
    else:
        ending = Text.assemble("  ", outcome, time)

    return _fitted(step, look, ending, width)


def subagent_line(step: TraceStep, look: Look, *, width: int) -> Text:
    """Return the line that opens the branch of a subagent."""
    return _fitted(step, look, Text(), width)


def running_line(step: TraceStep, look: Look, *, width: int, now: float, frame: str) -> Text:
    """Return the line of a step that runs."""
    clock = Text(f"  {frame} {now - step.started_at:.1f}s", "yellow")

    return _fitted(step, look, clock, width)


def _fitted(step: TraceStep, look: Look, ending: Text, width: int) -> Text:
    """Return guide, icon, name and subject, cut so that ``ending`` still fits."""
    style = agent_style(step.subagent or _agent_of(step.agent_path))
    line = Text.assemble(_guide(step.agent_path, look), (f"{_icon(step, look)} ", f"bold {style}"))
    line.append(_title(step), style)

    if subject := _subject(step):
        line.append(
            f"  {subject}" if _title(step) else subject, "" if step.kind == "tool" else "dim"
        )

    elif not _title(step):
        line.right_crop(1)

    line.truncate(max(width - ending.cell_len, 1), overflow="ellipsis")

    return line.append_text(ending)


# ---- More than a line ----


def trace_lines(trace: Trace, look: Look, *, width: int) -> list[Text]:
    """Return every line of the trace, with each branch opened and closed."""

    def lines_of(steps: list[TraceStep]) -> list[Text]:
        lines: list[Text] = []

        for step in steps:
            if step.subagent:
                lines += [subagent_line(step, look, width=width), *lines_of(step.children)]

            lines.append(step_line(step, look, width=width))

        return lines

    return lines_of(trace.steps)


def details_of(finished: ToolFinished, *, shows_change: bool) -> Text:
    """Return the end of what a failed call said, or the change that an edit made."""
    if has_failed(finished):
        lines = printable(finished.content).splitlines()[-_SHOWN_FAILURE_LINES:]
        return Text("\n".join(lines), "dim")

    changes = change_lines(finished.call.tool_name, finished.call.arguments) if shows_change else []
    details = coloured_changes(changes[:_SHOWN_CHANGE_LINES])

    if len(changes) > _SHOWN_CHANGE_LINES:
        details.append(f"\n... {len(changes) - _SHOWN_CHANGE_LINES} more lines", "dim")

    return details


# ---- Pieces ----


def _guide(agent_path: tuple[str, ...], look: Look) -> Text:
    """Return the guide lines of every subagent around a step."""
    return Text.assemble(*((look.guide, agent_style(name)) for name in agent_path[1:]))


def _agent_of(agent_path: tuple[str, ...]) -> str:
    """Return the subagent's name, or an empty text for the main agent."""
    return agent_path[-1] if len(agent_path) > 1 else ""


def _icon(step: TraceStep, look: Look) -> str:
    """Return the icon of a step."""
    if step.subagent:
        return look.subagents.get(step.subagent, look.agent)

    if step.kind == "tool":
        return look.tools.get(step.name, look.other_tool)

    return look.review if step.kind == "review" else look.agent


def _title(step: TraceStep) -> str:
    """Return the name of a step."""
    return step.subagent or ("review" if step.kind == "review" else step.name)


def _subject(step: TraceStep) -> str:
    """Return what a step is about, on one line."""
    if step.kind == "tool":
        # A refused call has no arguments here.
        changes = change_lines(step.name, step.arguments) if step.arguments else []
        added, removed = (sum(line.startswith(sign) for line in changes) for sign in "+-")
        amount = f"  +{added} -{removed}" if changes else ""

        return " ".join(printable(main_argument(step.arguments)).split()) + amount

    if step.outcome == "running":
        return "thinking"

    # The main agent's own words are on the screen already.
    return printable(step.text) if _agent_of(step.agent_path) else ""
