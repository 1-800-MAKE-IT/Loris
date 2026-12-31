"""How everything in the terminal looks: every colour and icon, in one place.

Contract
--------
- ``Look``: a frozen, slotted dataclass with the marks of one character set: an icon for each kind
  of step, a mark for each outcome, the guide lines of a branch, and the bar.
- ``UNICODE`` and ``PLAIN``: the two sets. ``look_for(encoding) -> Look`` picks ``PLAIN`` when the
  terminal's encoding cannot show the other.
- ``agent_style(name) -> str``: the colour of an agent. ``OUTCOME_STYLES``: those of the outcomes.

The rule behind it: **colour says who, icon says what, mark says how it went**. Nothing is said by
colour alone, so it also reads without colours.

This module does NOT draw anything (``trace_view.py`` and ``screen.py`` do).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from loris.terminal.trace import Outcome


@dataclass(frozen=True, slots=True)
class Look:
    """The marks of one character set."""

    agent: str
    subagents: Mapping[str, str]
    tools: Mapping[str, str]
    other_tool: str
    review: str
    outcomes: Mapping[Outcome, str]
    guide: str
    guide_end: str
    arrow: str
    full: str
    empty: str
    spinner: str


UNICODE: Final = Look(
    agent="◆",
    subagents=MappingProxyType({"worker": "◈", "explorer": "◇"}),
    tools=MappingProxyType(
        {
            "bash": "$",
            "read_file": "▤",
            "search_files": "⌕",
            "web_search": "⊕",
            "edit_file": "✎",
            "write_file": "✚",
            "load_skill": "✦",
        }
    ),
    other_tool="●",
    review="⚖",
    outcomes=MappingProxyType(
        {
            "running": "…",
            "done": "✓",
            "failed": "✗",
            "refused": "⊘",
            "waiting": "?",
            "stopped": "■",
        }
    ),
    guide="│ ",
    guide_end="╰ ",
    arrow="→",
    full="█",
    empty="░",
    spinner="dots",
)

PLAIN: Final = Look(
    agent="*",
    subagents=MappingProxyType({"worker": "W", "explorer": "E"}),
    tools=MappingProxyType(
        {
            "bash": "$",
            "read_file": "r",
            "search_files": "s",
            "web_search": "w",
            "edit_file": "e",
            "write_file": "+",
            "load_skill": "k",
        }
    ),
    other_tool="-",
    review="=",
    outcomes=MappingProxyType(
        {
            "running": "...",
            "done": "ok",
            "failed": "x",
            "refused": "no",
            "waiting": "?",
            "stopped": "stopped",
        }
    ),
    guide="| ",
    guide_end="` ",
    arrow=">",
    full="#",
    empty="-",
    spinner="line",
)

OUTCOME_STYLES: Final[Mapping[Outcome, str]] = MappingProxyType(
    {
        "running": "dim",
        "done": "green",
        "failed": "red",
        "refused": "yellow",
        "waiting": "yellow",
        "stopped": "yellow",
    }
)

_AGENT_STYLES: Final[Mapping[str, str]] = MappingProxyType(
    {"": "cyan", "worker": "magenta", "explorer": "blue"}
)


def look_for(encoding: str) -> Look:
    """Return the richest set that a terminal with ``encoding`` can show."""
    marks = (
        UNICODE.agent,
        *UNICODE.subagents.values(),
        *UNICODE.tools.values(),
        *UNICODE.outcomes.values(),
        UNICODE.review,
        UNICODE.guide_end,
        UNICODE.full,
    )

    try:
        "".join(marks).encode(encoding)
    except (UnicodeEncodeError, LookupError):
        return PLAIN

    return UNICODE


def agent_style(name: str) -> str:
    """Return the colour of the agent ``name``; the main agent's name is empty."""
    return _AGENT_STYLES.get(name, "white")
