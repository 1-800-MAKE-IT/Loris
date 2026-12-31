"""How everything in the terminal looks: every colour and icon, in one place.

Contract
--------
- An icon for each kind of step: ``AGENT``, ``SUBAGENTS`` and ``TOOLS`` by name, ``OTHER_TOOL`` and
  ``REVIEW``. ``OUTCOMES``: a mark for each outcome.
- ``GUIDE`` and ``GUIDE_END``: the lines of a branch. ``ARROW``. ``FULL`` and ``EMPTY``: the bar.
  ``SPINNER``: the name of Rich's spinner.
- ``OUTCOME_STYLES`` and ``agent_style(name) -> str``: the colours.

The rule behind it: **colour says who, icon says what, mark says how it went**. Nothing is said by
colour alone, so it also reads without colours. The program always writes UTF-8 (``cli.py``), so
one set of characters is enough.

This module does NOT draw anything (``trace_view.py`` and ``screen.py`` do).
"""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from loris.terminal.trace import Outcome

AGENT: Final = "◆"
SUBAGENTS: Final[Mapping[str, str]] = MappingProxyType({"worker": "◈", "explorer": "◇"})
TOOLS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "bash": "$",
        "read_file": "▤",
        "search_files": "⌕",
        "web_search": "⊕",
        "edit_file": "✎",
        "write_file": "✚",
        "load_skill": "✦",
    }
)
OTHER_TOOL: Final = "●"
REVIEW: Final = "⚖"
OUTCOMES: Final[Mapping[Outcome, str]] = MappingProxyType(
    {
        "running": "…",
        "done": "✓",
        "failed": "✗",
        "refused": "⊘",
        "waiting": "?",
        "stopped": "■",
    }
)

GUIDE: Final = "│ "
GUIDE_END: Final = "╰ "
ARROW: Final = "→"
FULL: Final = "█"
EMPTY: Final = "░"
SPINNER: Final = "dots"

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


def agent_style(name: str) -> str:
    """Return the colour of the agent ``name``; the main agent's name is empty."""
    return _AGENT_STYLES.get(name, "white")
