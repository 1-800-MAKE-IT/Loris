"""The ``edit_file`` tool: replaces one exact piece of text in a file.

Contract
--------
- ``EditFileArguments``: ``{path, old_text, new_text, replace_all}``.
- ``edit_file_definition(workspace) -> ToolDefinition``. The tool replaces ``old_text``, which
  must occur exactly once, or every occurrence with ``replace_all``.
  - A line break in ``old_text`` matches either kind of line ending; ``new_text`` gets the kind
    the file mostly uses. All other text, a byte-order mark included, stays as it was.

Errors the model can act on, with the file unchanged: text that is missing or occurs more than
once, an edit that changes nothing, and a file that cannot be read as text or written.

This module does NOT guess: text that nearly matches is not replaced.
"""

import re
from typing import Final

from pydantic import Field

from base_harness.config import HarnessDataModel
from base_harness.errors import ToolExecutionError
from base_harness.tools import NoConfiguration, ToolDefinition
from base_harness.types import ToolName
from coding_harness.tools.file_text import read_text, with_line_endings_of
from coding_harness.workspace import Workspace

_DESCRIPTION: Final = (
    "Replace text in a file. `old_text` must match the file exactly, indentation included, and "
    "occur once; add surrounding lines to make it unique, or set `replace_all`."
)


class EditFileArguments(HarnessDataModel):
    """The input of the ``edit_file`` tool."""

    path: str = Field(min_length=1, description="Relative to the workspace root, or absolute.")
    old_text: str = Field(min_length=1)
    new_text: str
    replace_all: bool = False


def edit_file_definition(
    workspace: Workspace,
) -> ToolDefinition[EditFileArguments, NoConfiguration]:
    """Return the ``edit_file`` tool over ``workspace``."""

    async def edit(arguments: EditFileArguments, _: NoConfiguration) -> str:
        """Replace the text and say how often."""
        text = await read_text(workspace, arguments.path)
        pattern = _either_line_ending(arguments.old_text)

        # ---- 1. The text must be there, once ----
        # Looking ahead also counts places that overlap: "aa" is in "aaa" twice.
        count = len(re.findall(f"(?={pattern.pattern})", text))

        if count == 0:
            raise ToolExecutionError(
                f"old_text was not found in {arguments.path}.",
                hint="Read that part of the file again and copy the text exactly.",
            )

        if count > 1 and not arguments.replace_all:
            raise ToolExecutionError(
                f"old_text occurs {count} times in {arguments.path}.",
                hint="Add surrounding lines to make it unique, or set replace_all.",
            )

        # ---- 2. The new text; a function, so that its backslashes mean nothing ----
        new_text = with_line_endings_of(arguments.new_text, text)
        edited, replaced = pattern.subn(lambda _: new_text, text)

        if edited == text:
            raise ToolExecutionError("old_text and new_text are the same; nothing changed.")

        await workspace.write_file(arguments.path, edited.encode("utf-8"))

        return f"Replaced {replaced} occurrence{'s' if replaced > 1 else ''} in {arguments.path}."

    return ToolDefinition(
        name=ToolName("edit_file"),
        description=_DESCRIPTION,
        arguments_model=EditFileArguments,
        configuration_model=NoConfiguration,
        function=edit,
    )


def _either_line_ending(text: str) -> re.Pattern[str]:
    """Return a pattern for exactly ``text``, whichever line endings the file has."""
    lines = text.replace("\r\n", "\n").split("\n")

    return re.compile("\r?\n".join(re.escape(line) for line in lines))
