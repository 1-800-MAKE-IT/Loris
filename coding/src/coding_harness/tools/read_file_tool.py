"""The ``read_file`` tool: a page of a text file.

Contract
--------
- ``ReadFileArguments``: ``{path, first_line, line_count}``; lines 1 to 400 by default.
- ``read_file_definition(workspace) -> ToolDefinition``. The tool returns a header with the true
  range, ``lines 1-263 of 1210``, then those lines, whole and as they are in the file.
  - Fewer lines than asked come back when they would pass the output limit.
  - A single line over the limit is cut, and the header says so.
  - An empty file gives ``(empty file)``.

Errors the model can act on: a missing, unreadable or non-text file, and a first line past the
end of the file.

This module does NOT number the lines: the numbers would cost tokens and end up in edits.
"""

from typing import Final

from pydantic import Field

from base_harness.config import HarnessDataModel
from base_harness.errors import ToolExecutionError
from base_harness.tools import NoConfiguration, ToolDefinition
from base_harness.types import ToolName
from coding_harness.tools.file_text import BYTE_ORDER_MARK, read_text
from coding_harness.tools.output_limits import MAXIMUM_OUTPUT_CHARACTERS, whole_lines_that_fit
from coding_harness.workspace import Workspace

_DESCRIPTION: Final = (
    "Read lines of a text file. The first line of the result says which lines it holds and how "
    "many the file has."
)


class ReadFileArguments(HarnessDataModel):
    """The input of the ``read_file`` tool."""

    path: str = Field(min_length=1, description="Relative to the workspace root, or absolute.")
    first_line: int = Field(default=1, ge=1)
    line_count: int = Field(default=400, ge=1)


def read_file_definition(
    workspace: Workspace,
) -> ToolDefinition[ReadFileArguments, NoConfiguration]:
    """Return the ``read_file`` tool over ``workspace``."""

    async def read(arguments: ReadFileArguments, _: NoConfiguration) -> str:
        """Return the page the model asked for."""
        text = (await read_text(workspace, arguments.path)).removeprefix(BYTE_ORDER_MARK)
        lines = text.replace("\r\n", "\n").removesuffix("\n").split("\n")

        if not text:
            return "(empty file)"

        if arguments.first_line > len(lines):
            raise ToolExecutionError(f"{arguments.path} has only {len(lines)} lines.")

        return _page(lines, arguments.first_line, arguments.line_count)

    return ToolDefinition(
        name=ToolName("read_file"),
        description=_DESCRIPTION,
        arguments_model=ReadFileArguments,
        configuration_model=NoConfiguration,
        function=read,
    )


def _page(lines: list[str], first_line: int, line_count: int) -> str:
    """Return up to ``line_count`` lines that fit in the output limit, under their header."""
    wanted = lines[first_line - 1 : first_line - 1 + line_count]
    shown = wanted[: whole_lines_that_fit(wanted)]

    # ---- One line longer than a whole result ----
    if not shown:
        start = wanted[0][:MAXIMUM_OUTPUT_CHARACTERS]

        return (
            f"line {first_line} of {len(lines)}, only its first {len(start)} of "
            f"{len(wanted[0])} characters\n{start}"
        )

    last_line = first_line + len(shown) - 1

    return "\n".join([f"lines {first_line}-{last_line} of {len(lines)}", *shown])
