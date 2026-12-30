"""Files as text, for the tools that read and change them.

Contract
--------
- ``async read_text(workspace, path) -> str``: the file's text exactly as stored, its line
  endings and byte-order mark included. ``ToolExecutionError`` when it is not UTF-8 text.
- ``with_line_endings_of(text, existing) -> str``: ``text`` with the line ending that most lines
  of ``existing`` use; unchanged when ``existing`` has no line ending.
- ``BYTE_ORDER_MARK``: the invisible first character of some Windows files.

The model always works with plain line feeds. These two functions let the tools show it
such text and still leave a Windows file a Windows file.

This module does NOT write files or cut long ones.
"""

from typing import Final

from base_harness.errors import ToolExecutionError
from coding_harness.workspace import Workspace

BYTE_ORDER_MARK: Final = "\ufeff"


async def read_text(workspace: Workspace, path: str) -> str:
    """Return the text of the file at ``path``, exactly as stored."""
    content = await workspace.read_file(path)

    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as error:
        raise _not_text(path) from error

    if "\0" in text:
        raise _not_text(path)

    return text


def with_line_endings_of(text: str, existing: str) -> str:
    """Return ``text`` with the line ending that most lines of ``existing`` use."""
    if "\n" not in existing:
        return text

    plain = text.replace("\r\n", "\n")
    uses_windows_endings = existing.count("\r\n") * 2 > existing.count("\n")

    return plain.replace("\n", "\r\n") if uses_windows_endings else plain


def _not_text(path: str) -> ToolExecutionError:
    """Return the error for a file that is not text."""
    return ToolExecutionError(
        f"{path} is not UTF-8 text.", hint="Use bash with a program that knows its format."
    )
