"""Keeps what a tool returns short enough for the conversation, and says what is missing.

Contract
--------
- ``MAXIMUM_OUTPUT_CHARACTERS``: the most text of one tool result, about 4,000 tokens. The line
  that says what is missing comes on top.
- ``keep_start_and_end(text) -> str``: for a command, whose errors come last: over the limit, the
  first and last halves of it, with a line between them that counts the characters left out.
- ``whole_lines_that_fit(lines) -> int``: how many of the first ``lines`` fit, line breaks
  included.

All are pure. This module does NOT know any tool; each says how to get the rest.
"""

from collections.abc import Sequence
from typing import Final

MAXIMUM_OUTPUT_CHARACTERS: Final = 16_000


def keep_start_and_end(text: str) -> str:
    """Return ``text``, with its middle left out when it is too long."""
    left_out = len(text) - MAXIMUM_OUTPUT_CHARACTERS

    if left_out <= 0:
        return text

    half = MAXIMUM_OUTPUT_CHARACTERS // 2

    return f"{text[:half]}\n[... {left_out} characters left out ...]\n{text[-half:]}"


def whole_lines_that_fit(lines: Sequence[str]) -> int:
    """Return how many of the first lines fit in the limit."""
    size = 0

    for count, line in enumerate(lines):
        size += len(line) + 1

        if size > MAXIMUM_OUTPUT_CHARACTERS:
            return count

    return len(lines)
