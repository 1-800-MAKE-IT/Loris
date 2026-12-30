"""The ``emit_output`` tool: how every agent hands in its final, Pydantic-validated answer.

Contract
--------
Public names:
- ``EMIT_OUTPUT_TOOL_NAME``: ``ToolName("emit_output")``, the one spelling of the name;
  no other tool of an agent may use it.
- ``EMIT_OUTPUT_DESCRIPTION``: the tool's fixed description, telling the model to call
  it alone, with arguments that match the schema exactly.
- ``emit_output_tool_description(output_model) -> ToolDescription``:
  ``tool_description_for(EMIT_OUTPUT_TOOL_NAME, EMIT_OUTPUT_DESCRIPTION, output_model)``,
  so the input schema is the output model's JSON schema.

Inputs and outputs: ``AgentLoop`` puts this description last in the agent's tool list; the
tools node validates the call's arguments against the same ``output_model``.

This module does NOT validate outputs (``tools_node.py`` does, with
``validate_tool_arguments``).
"""

from typing import Final

from pydantic import BaseModel

from base_harness.tools import tool_description_for
from base_harness.types import ToolDescription, ToolName

EMIT_OUTPUT_TOOL_NAME: Final = ToolName("emit_output")

EMIT_OUTPUT_DESCRIPTION: Final = (
    "Submit your final answer. Call this alone, when the task is complete. "
    "The arguments must match the schema exactly."
)

# ---- Tool parameter ----


def emit_output_tool_description(output_model: type[BaseModel]) -> ToolDescription:
    """Return what a model is told about ``emit_output`` for ``output_model``."""
    return tool_description_for(EMIT_OUTPUT_TOOL_NAME, EMIT_OUTPUT_DESCRIPTION, output_model)
