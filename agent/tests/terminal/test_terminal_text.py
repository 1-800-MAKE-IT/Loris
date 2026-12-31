"""The text functions of the terminal.

Contract under test (``markdown_blocks.py``, ``tool_text.py``, ``command_names.py``):
- a reply comes back in whole blocks, whatever pieces it arrives in, and nothing is lost;
- a code block and a list item with several paragraphs stay whole;
- control characters are made visible, so a command cannot hide a part of itself;
- an edit is shown as a diff, a new file as added lines, anything else as nothing;
- a path at the start of a message is not a command, and an alias stands for one.
"""

import pytest

from base_harness.types import ToolCall, ToolCallIdentifier, ToolName
from loris.terminal.command_names import ALIASES, COMMANDS, parse_command
from loris.terminal.markdown_blocks import MarkdownBlocks
from loris.terminal.tool_text import change_lines, printable, tool_call_line

BLOCKS = [
    "# Title\n\n",
    "One\nparagraph.\n\n",
    "- item\n\n  more of it\n\n",
    "````python\na = 1\n\n```\nb = 2\n````\n\n",
    "The end.",
]


@pytest.mark.parametrize("piece_size", [1, 7, 1_000])
def test_a_reply_is_cut_into_whole_blocks(piece_size: int) -> None:
    text = "".join(BLOCKS)
    blocks = MarkdownBlocks()

    pieces = [text[start : start + piece_size] for start in range(0, len(text), piece_size)]
    finished = [block for piece in pieces if (block := blocks.add(piece))]

    if piece_size == 1:
        assert [*finished, blocks.rest()] == BLOCKS
    else:
        assert "".join([*finished, blocks.rest()]) == text
    assert blocks.rest() == ""


def test_control_characters_are_shown() -> None:
    call = ToolCall(
        ToolCallIdentifier("call-1"), ToolName("bash"), {"command": "rm -r x\x1b[2K\rls\nls"}
    )

    assert tool_call_line(call) == r"bash  rm -r x\x1b[2K\rls ls"
    assert printable("a\u202eb\tc\r\nd") == "a\\u202eb\tc\nd"
    assert printable("1\u00a0000 x\u200dy") == "1\u00a0000 x\u200dy"  # As in French, and in emoji.


def test_an_edit_is_shown_as_a_diff() -> None:
    edit = {"path": "a.py", "old_text": "one\ntwo\nthree", "new_text": "one\n2\nthree"}

    assert change_lines("edit_file", edit) == [" one", "-two", "+2", " three"]
    assert change_lines("write_file", {"path": "a", "content": "x\ny"}) == ["+x", "+y"]
    assert change_lines("bash", {"command": "ls"}) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("/help", ("/help", "")),
        ("/resume  2 ", ("/chats", "2")),
        ("/etc/hosts is wrong", None),
        ("fix /help", None),
    ],
)
def test_a_command_is_one_word_after_a_slash(text: str, expected: tuple[str, str] | None) -> None:
    assert parse_command(text) == expected
    assert set(ALIASES.values()) <= set(COMMANDS)
