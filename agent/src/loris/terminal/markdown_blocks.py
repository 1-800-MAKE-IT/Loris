"""Markdown for the terminal: the finished blocks of a growing reply, and how they are shown.

Contract
--------
``terminal_markdown(text) -> rich.markdown.Markdown``: ``text``, ready to print. ``<tags>`` are
shown as they are, where Rich alone would leave them out, and links show their address.

``MarkdownBlocks`` cuts a reply that is still being written:
- ``add(piece) -> str``: takes the next piece and returns the text that is now finished, or an
  empty text. Finished text ends before a line that starts a new block: one that follows an empty
  line, is not indented and is not inside a code fence. So a list item keeps its indented
  paragraphs, and a code block stays whole.
- ``unfinished``: the text that was not returned yet.
- ``rest() -> str``: what is left when the reply ends, and starts afresh.

All text comes back once and in order. A block is shown when it can no longer change, so nothing
on the screen is ever drawn twice.

This module does NOT print anything (``screen.py`` does).
"""

from typing import Final

from markdown_it import MarkdownIt
from rich.markdown import Markdown

_FENCES: Final = ("```", "~~~")

# The parser that Rich uses itself, except that HTML is plain text.
_PARSER: Final = MarkdownIt(options_update={"html": False}).enable(["strikethrough", "table"])


def terminal_markdown(text: str) -> Markdown:
    """Return ``text`` as Markdown to print."""
    markdown = Markdown(text, hyperlinks=False)
    markdown.parsed = _PARSER.parse(text)

    return markdown


class MarkdownBlocks:
    """The unfinished end of a reply."""

    def __init__(self) -> None:
        self._text = ""

    @property
    def unfinished(self) -> str:
        """What was added and not returned yet."""
        return self._text

    def add(self, piece: str) -> str:
        """Add ``piece`` and return what is finished."""
        self._text += piece
        end = _end_of_finished_blocks(self._text)
        finished, self._text = self._text[:end], self._text[end:]

        return finished

    def rest(self) -> str:
        """Return what is left."""
        rest, self._text = self._text, ""

        return rest


def _end_of_finished_blocks(text: str) -> int:
    """Return where the last block starts, which may still grow."""
    end = 0
    position = 0
    open_fence = ""
    follows_empty_line = False

    for line in text.splitlines(keepends=True):
        content = line.strip()

        if follows_empty_line and content and not open_fence and not line[0].isspace():
            end = position

        if open_fence:
            # Only a line of the same marks, at least as many, closes a code block.
            if content.startswith(open_fence) and not content.strip(open_fence[0]):
                open_fence = ""
        elif content.startswith(_FENCES):
            open_fence = content[: len(content) - len(content.lstrip(content[0]))]

        follows_empty_line = not content
        position += len(line)

    return end
