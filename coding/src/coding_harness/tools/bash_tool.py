"""The ``bash`` tool: runs a command in the workspace.

Contract
--------
- ``BashArguments``: ``{command, timeout_seconds}``; 120 seconds by default, at most 600.
- ``bash_definition(workspace) -> ToolDefinition``. The tool returns what the command printed,
  with its middle left out when it is long, then one line in brackets: the exit code, or why the
  command was stopped.

A failing command is a normal result, not a tool error: its output is what the model needs.

This module does NOT start processes (the workspace does) or ask for approval.
"""

from typing import Final

from pydantic import Field

from base_harness.config import HarnessDataModel
from base_harness.tools import NoConfiguration, ToolDefinition
from base_harness.types import ToolName
from coding_harness.tools.output_limits import keep_start_and_end
from coding_harness.workspace import Workspace

_DESCRIPTION: Final = (
    "Run a command in bash and get its output and exit code. Each call starts in the workspace "
    "root; `cd` and variables do not carry over. There is no input, so pass flags that avoid "
    "questions. Start a server in the background with its output sent to a file."
)


class BashArguments(HarnessDataModel):
    """The input of the ``bash`` tool."""

    command: str = Field(min_length=1)
    timeout_seconds: int = Field(default=120, ge=1, le=600)


def bash_definition(workspace: Workspace) -> ToolDefinition[BashArguments, NoConfiguration]:
    """Return the ``bash`` tool over ``workspace``."""

    async def run(arguments: BashArguments, _: NoConfiguration) -> str:
        """Run the command and describe how it ended."""
        result = await workspace.run_script(
            arguments.command, timeout_seconds=arguments.timeout_seconds
        )

        endings = {
            "finished": f"[exit code {result.exit_code}]",
            "timed_out": f"[killed: still running after {arguments.timeout_seconds} seconds]",
            "too_much_output": "[killed: it printed too much]",
        }

        output = result.output.replace("\r\n", "\n").rstrip() or "(no output)"

        return f"{keep_start_and_end(output)}\n{endings[result.ending]}"

    return ToolDefinition(
        name=ToolName("bash"),
        description=_DESCRIPTION,
        arguments_model=BashArguments,
        configuration_model=NoConfiguration,
        function=run,
    )
