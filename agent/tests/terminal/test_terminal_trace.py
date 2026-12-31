"""The trace of a response: events in, lines of text out.

Contract under test (``trace.py``, ``trace_view.py``, ``summary_line.py``, ``context_bar.py``,
``look.py``, ``banner.py``, ``live_region.py``, ``response_view.py``):
- events of nested agents become one tree, also when a call stops for the user and goes on;
- a call without a start was refused, and a command that failed is shown as failed;
- each line has its icon, its guide and its ending at any width, in both character sets;
- control characters of a model never reach the terminal;
- the summary counts every agent and warns when the context is nearly full.
"""

import io
import json
from typing import Any

import pytest
from rich.console import Console
from rich.text import Text

from base_harness.observability import EventScope
from base_harness.observability.events import (
    GateVerdictIssued,
    ModelCallCompleted,
    ModelCallStarted,
    ToolCallCompleted,
    ToolCallStarted,
)
from base_harness.types import TokenUsage
from loris.terminal.banner import banner
from loris.terminal.live_region import live_region
from loris.terminal.response_view import ResponseView
from loris.terminal.summary_line import summary_line
from loris.terminal.trace import Trace
from loris.terminal.trace_recorder import TraceRecorder
from loris.terminal.trace_view import trace_lines

MAIN = ("loris",)
WORKER = ("loris", "worker")


class Story:
    """Plays events of a response at a clock of its own."""

    def __init__(self) -> None:
        self.recorder = TraceRecorder()
        self.now = 100.0

    def _scope(self, path: tuple[str, ...]) -> Any:
        return EventScope("thread", "run", path)  # type: ignore[arg-type]

    def turn(self, path: tuple[str, ...], text: str = "") -> None:
        model: Any = "test-model"
        self.recorder.handle(ModelCallStarted(self._scope(path), self.now, model, "x"))
        self.now += 2
        usage = TokenUsage(input_tokens=1_000, output_tokens=50)
        self.recorder.handle(
            ModelCallCompleted(
                self._scope(path), self.now, model, "x", usage, 0.0, 2.0, None, text, None
            )
        )

    def start(self, agent_path: tuple[str, ...], name: Any, /, **arguments: object) -> None:
        self.recorder.handle(
            ToolCallStarted(self._scope(agent_path), self.now, name, name, json.dumps(arguments))
        )

    def end(self, path: tuple[str, ...], name: Any, output: str = "", ok: bool = True) -> None:
        self.now += 1
        self.recorder.handle(
            ToolCallCompleted(self._scope(path), self.now, name, name, ok, 1.0, output)
        )

    def verdict(self, path: tuple[str, ...], approved: bool, feedback: str = "") -> None:
        self.recorder.handle(GateVerdictIssued(self._scope(path), self.now, approved, feedback))


@pytest.fixture
def story() -> Story:
    """A worker that stops for an approval, fails a command and is sent back by its gate."""
    story = Story()
    story.turn(MAIN, "I hand it over.")
    story.start(MAIN, "delegate_to_worker", task="Fix add\nin \x1b[2Jsums.py", context="c")
    story.turn(WORKER, "I look first.")
    story.start(WORKER, "edit_file", path="sums.py", old_text="a\nb", new_text="a\nc\nd")
    story.end(WORKER, "edit_file", "Edited.")

    story.recorder.pause("waiting", now=story.now)
    story.now += 500  # The user thinks about it.
    story.start(MAIN, "delegate_to_worker", task="Fix add", context="c")

    story.start(WORKER, "bash", command="pytest -q")
    story.end(WORKER, "bash", "1 failed [exit code 1]")
    story.end(WORKER, "write_file")
    story.turn(WORKER)
    story.verdict(WORKER, approved=False, feedback="b.py was missed.")
    story.end(MAIN, "delegate_to_worker", "Done.")

    return story


def test_the_whole_trace_reads_as_a_tree(story: Story) -> None:
    lines = [line.plain for line in trace_lines(story.recorder.trace, width=80)]

    assert lines == [
        "◆  2.0s  1,000 → 50 tokens",
        "◈ worker  Fix add in \\x1b[2Jsums.py",
        "│ ◆ I look first.  2.0s  1,000 → 50 tokens",
        "│ ✎ edit_file  sums.py  +2 -1  ✓ 1.0s",
        "│ $ bash  pytest -q  ✗ 1.0s",
        "│ ✚ write_file  ⊘ 0.0s",
        "│ ⚖ review  b.py was missed.  ✗ 2.0s",
        "╰ ✓ 8.0s",
    ]


def test_a_narrow_window_keeps_the_ending(story: Story) -> None:
    lines = trace_lines(story.recorder.trace, width=32)

    assert max(line.cell_len for line in lines) <= 32
    assert lines[4].plain.endswith("  ✗ 1.0s")


@pytest.mark.parametrize(
    ("tokens", "limit", "ending"),
    [
        (21_000, 75_000, "context ███░░░░░░░ 28%"),
        (90_000, 75_000, "context ██████████ 100%"),
    ],
)
def test_the_summary_counts_every_agent(story: Story, tokens: int, limit: int, ending: str) -> None:
    line = summary_line(
        story.recorder.trace,
        seconds=18.0,
        cost=0.0121,
        context_tokens=tokens,
        context_limit=limit,
    )

    counts = "18.0s · 3 agent turns · 3 tool calls · 1 subagent · $0.0121 · "
    assert line.plain == counts + ending


def test_a_free_response_without_calls_has_a_short_summary() -> None:
    line = summary_line(Trace(), seconds=1.0, cost=0.0, context_tokens=1, context_limit=100)

    assert line.plain == "1.0s · context ░░░░░░░░░░ 1%"


@pytest.mark.parametrize(("width", "has_picture"), [(100, True), (40, False)])
def test_the_banner_fits_the_window(width: int, has_picture: bool) -> None:
    text = banner(model="qwen4-35b", mode="ask", folder="C:/work" * 20, width=width).plain

    assert ("##(O)#" in text) is has_picture
    assert max(len(line) for line in text.splitlines()) <= width
    assert "qwen4-35b" in text
    assert text.isascii()


def test_steps_are_printed_once_and_never_control_the_terminal() -> None:
    shown = io.StringIO()
    story = Story()
    view = ResponseView(Console(file=shown, width=100), story.recorder)
    view.begin(context_tokens=0, context_limit=1_000)

    story.start(MAIN, "delegate_to_worker", task="Fix it", context="c")
    story.turn(WORKER, "Done.")
    story.turn(WORKER, '{"approved": true}')
    story.verdict(WORKER, approved=True)
    story.end(MAIN, "delegate_to_worker", "Done.")
    story.end(MAIN, "x\n\x1b[2J", ok=False)

    assert [line.rstrip() for line in shown.getvalue().splitlines()] == [
        "◈ worker  Fix it",
        "│ ◆ Done.  2.0s  1,000 → 50 tokens",
        "│ ⚖ review  ✓ 2.0s",
        "╰ ✓ 5.0s",
        "● x \\x1b[2J  ⊘ 0.0s",
    ]


@pytest.mark.parametrize("opening", ["", "```python\n"])
def test_a_long_text_shows_its_end_and_leaves_room(opening: str) -> None:
    text = opening + "".join(f"- line {number}\n" for number in range(5_000))
    shown = io.StringIO()
    console = Console(file=shown, width=80, height=12)

    region = live_region(console, Trace(), text=text, summary=Text("now"), now=0.0)
    console.print(region)

    lines = shown.getvalue().splitlines()
    assert len(lines) < 12
    assert "line 4999" in shown.getvalue()
    assert "line 4900" not in shown.getvalue()
