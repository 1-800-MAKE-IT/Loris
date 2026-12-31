"""The trace of one response: every step of the main agent and its subagents, as plain data.

Contract
--------
- ``TraceStep``: one step. A ``turn`` is one reply of a model, a ``tool`` one tool call, and a
  ``review`` one verdict of a gate. ``children`` are the steps of the subagent that a call started.
- ``Trace``: the steps of the main agent, and ``counts() -> TraceCounts`` over all of them.
- ``Outcome``: how a step went, or that it still runs.
- ``call_failed(tool_name, output, *, is_error) -> bool``: whether a call went wrong, as a person
  would see it.

This module does NOT fill a trace (``trace_recorder.py``) or draw one (``trace_view.py``).
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Final, Literal

type Outcome = Literal["running", "done", "failed", "refused", "waiting", "stopped"]

DELEGATE_PREFIX: Final = "delegate_to_"


# ---- Data ----


@dataclass(slots=True)
class TraceStep:
    """One step of one agent."""

    kind: Literal["turn", "tool", "review"]
    agent_path: tuple[str, ...]
    started_at: float
    name: str = ""
    identifier: str = ""
    arguments: Mapping[str, object] = field(default_factory=dict)
    outcome: Outcome = "running"
    seconds: float = 0.0
    tokens: tuple[int, int] | None = None
    text: str = ""
    children: list["TraceStep"] = field(default_factory=list)

    @property
    def subagent(self) -> str:
        """The name of the subagent that this call starts, or an empty text."""
        return self.name.removeprefix(DELEGATE_PREFIX) if self._is_delegation else ""

    @property
    def _is_delegation(self) -> bool:
        return self.name.startswith(DELEGATE_PREFIX)


@dataclass(frozen=True, slots=True)
class TraceCounts:
    """How much one response took."""

    turns: int
    tool_calls: int
    subagents: int


@dataclass(slots=True)
class Trace:
    """Everything one response did, in order."""

    steps: list[TraceStep] = field(default_factory=list)

    def all_steps(self) -> Iterator[TraceStep]:
        """Yield every step, each before its children."""
        waiting = list(reversed(self.steps))

        while waiting:
            step = waiting.pop()
            yield step
            waiting.extend(reversed(step.children))

    def counts(self) -> TraceCounts:
        """Return the totals; a call that starts a subagent counts as a subagent only."""
        steps = list(self.all_steps())

        return TraceCounts(
            turns=sum(step.kind != "tool" for step in steps),
            tool_calls=sum(step.kind == "tool" and not step.subagent for step in steps),
            subagents=sum(bool(step.subagent) for step in steps),
        )


def call_failed(tool_name: str, output: str, *, is_error: bool) -> bool:
    """Return whether a call went wrong, as a person would see it.

    A command that ends with another exit code than 0 is a normal result to the model.
    """
    return is_error or (tool_name == "bash" and not output.rstrip().endswith("[exit code 0]"))
