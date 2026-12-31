"""``TraceRecorder``: turns the library's events into the trace of a response.

Contract
--------
``TraceRecorder`` is an ``EventSink`` of the library, so it sees every agent.
- ``begin()``: starts an empty trace, for a new response. ``trace`` is the current one;
- ``watch(listener)``: ``listener(step)`` is called when a step starts and when it ends;
- ``pause(outcome)``: ends every open step as ``waiting`` (for the user) or ``stopped``. The
  listener hears of the stopped ones. A call that waited and goes on is the same step again, and
  the time in between does not count.

How a subagent finds its place: the events of an agent carry its path, and its parent has one open
call ``delegate_to_<name>``. Calls that start subagents run one at a time.
The arguments are whole only if the ``EventDispatcher`` does not cut its previews.

A call that is answered without having started was refused.

This module does NOT draw (``trace_view.py``) or decide what is printed when
(``response_view.py``).
"""

import json
from collections.abc import Callable
from typing import Literal

from base_harness.observability.events import (
    GateVerdictIssued,
    HarnessEvent,
    ModelCallCompleted,
    ModelCallFailed,
    ModelCallStarted,
    ToolCallCompleted,
    ToolCallStarted,
)
from loris.terminal.trace import Outcome, Trace, TraceStep, call_failed


class TraceRecorder:
    """Turns the library's events into a trace."""

    def __init__(self) -> None:
        self.trace = Trace()
        self._listener: Callable[[TraceStep], None] = lambda _: None

    def begin(self) -> None:
        """Start the trace of a new response."""
        self.trace = Trace()

    def watch(self, listener: Callable[[TraceStep], None]) -> None:
        """Call ``listener`` whenever a step starts or ends."""
        self._listener = listener

    def pause(self, outcome: Literal["waiting", "stopped"], *, now: float) -> None:
        """End every open step, because the response stops here."""
        open_steps = [step for step in self.trace.all_steps() if step.outcome == "running"]

        for step in reversed(open_steps):  # Each branch ends before the call it hangs on.
            step.outcome, step.seconds = outcome, now - step.started_at

            if outcome == "stopped":
                self._listener(step)

    def handle(self, event: HarnessEvent) -> None:
        """Take one event into the trace."""
        path = tuple(event.scope.agent_path)
        now = event.occurred_at

        match event:
            case ModelCallStarted():
                self._start(TraceStep("turn", path, now))
            case ModelCallCompleted():
                step = self._open_step(path, "turn")
                usage = event.usage
                step.tokens = (usage.total_input_tokens, usage.output_tokens)
                step.text = event.text_preview
                self._end(step, "done", event.latency_seconds)
            case ModelCallFailed():
                self._end(self._open_step(path, "turn"), "failed", event.latency_seconds)
            case GateVerdictIssued():
                # The call was a turn until now: only its verdict says that it was a review.
                step = self._siblings(path)[-1]
                step.kind, step.text = "review", event.feedback_preview
                step.outcome = "done" if event.approved else "failed"
                self._listener(step)
            case ToolCallStarted():
                self._start_call(event, path)
            case ToolCallCompleted():
                self._end_call(event, path)
            case _:
                pass  # The rest is about the agents' own bookkeeping.

    # ---- Calls ----

    def _start_call(self, event: ToolCallStarted, path: tuple[str, ...]) -> None:
        """Start a tool call, or go on with one that waited for the user."""
        for step in self._siblings(path):
            if step.identifier == event.tool_call_identifier:
                step.outcome, step.started_at = "running", event.occurred_at - step.seconds
                return

        try:
            arguments = json.loads(event.arguments_preview)
        except ValueError:
            arguments = {}  # What the model wrote was no JSON; the tool will say so.

        self._start(
            TraceStep(
                "tool",
                path,
                event.occurred_at,
                name=event.tool_name,
                identifier=event.tool_call_identifier,
                arguments=arguments if isinstance(arguments, dict) else {},
            )
        )

    def _end_call(self, event: ToolCallCompleted, path: tuple[str, ...]) -> None:
        """End a tool call; one that never started was refused."""
        siblings = self._siblings(path)
        step = next((s for s in siblings if s.identifier == event.tool_call_identifier), None)

        if step is None:
            step = TraceStep("tool", path, event.occurred_at, name=event.tool_name)
            siblings.append(step)
            self._end(step, "refused", 0.0)
            return

        step.text = event.output_preview
        failed = call_failed(step.name, event.output_preview, is_error=not event.succeeded)
        self._end(step, "failed" if failed else "done", event.occurred_at - step.started_at)

    # ---- Steps ----

    def _start(self, step: TraceStep) -> None:
        """Add a step to its agent's."""
        self._siblings(step.agent_path).append(step)
        self._listener(step)

    def _end(self, step: TraceStep, outcome: Outcome, seconds: float) -> None:
        """Close a step."""
        step.outcome, step.seconds = outcome, seconds
        self._listener(step)

    def _siblings(self, path: tuple[str, ...]) -> list[TraceStep]:
        """Return the steps of the agent at ``path``, whose first name is the main agent's."""
        steps = self.trace.steps

        for name in path[1:]:
            steps = next(step for step in reversed(steps) if step.subagent == name).children

        return steps

    def _open_step(self, path: tuple[str, ...], kind: str) -> TraceStep:
        """Return the running step of this kind."""
        return next(
            step
            for step in reversed(self._siblings(path))
            if step.kind == kind and step.outcome == "running"
        )
