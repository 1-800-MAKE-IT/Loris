"""The ``write_file`` tool: creates a file, or replaces all of one.

Contract
--------
- ``WriteFileArguments``: ``{path, content}``.
- ``write_file_definition(workspace) -> ToolDefinition``. The tool writes ``content`` as UTF-8
  and creates missing folders. A text file that is replaced keeps its kind of line ending and
  its byte-order mark; a new file gets the content exactly as given. The first note in the
  agent's own notes folder also makes git ignore that folder.

Errors the model can act on: a file that cannot be written.

This module does NOT protect an existing file: the approval shows the change first.
"""

from typing import Final

from pydantic import Field

from base_harness.config import HarnessDataModel
from base_harness.errors import ToolExecutionError
from base_harness.tools import NoConfiguration, ToolDefinition
from base_harness.types import ToolName
from loris.tools.file_text import BYTE_ORDER_MARK, read_text, with_line_endings_of
from loris.workspace import Workspace, is_note, keep_notes_out_of_git

_DESCRIPTION: Final = (
    "Create a file with this content, or replace the whole file. Use edit_file for a change to "
    "part of a file."
)


class WriteFileArguments(HarnessDataModel):
    """The input of the ``write_file`` tool."""

    path: str = Field(min_length=1, description="Relative to the workspace root, or absolute.")
    content: str


def write_file_definition(
    workspace: Workspace,
) -> ToolDefinition[WriteFileArguments, NoConfiguration]:
    """Return the ``write_file`` tool over ``workspace``."""

    async def write(arguments: WriteFileArguments, _: NoConfiguration) -> str:
        """Write the file and confirm it."""
        if is_note(workspace.resolve(arguments.path), workspace):
            await keep_notes_out_of_git(workspace)

        try:
            existing = await read_text(workspace, arguments.path)
        except ToolExecutionError:
            existing = ""  # A new file, or one that is not text.

        content = with_line_endings_of(arguments.content, existing)

        if existing.startswith(BYTE_ORDER_MARK):
            content = BYTE_ORDER_MARK + content.removeprefix(BYTE_ORDER_MARK)

        await workspace.write_file(arguments.path, content.encode("utf-8"))

        return f"Wrote {arguments.path}."

    return ToolDefinition(
        name=ToolName("write_file"),
        description=_DESCRIPTION,
        arguments_model=WriteFileArguments,
        configuration_model=NoConfiguration,
        function=write,
    )
