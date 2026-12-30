"""What a model is told about a tool, and the tool calls it asks for, as immutable values.

Contract
--------
Public names:
- ``ToolDescription``: frozen, slotted dataclass ``{name: ToolName, description: str,
  input_schema: Mapping[str, object]}``: one tool as a model sees it. ``input_schema`` is the
  JSON schema of the tool's arguments. Each provider writes it in its own format.
- ``ToolCall``: frozen, slotted dataclass ``{tool_call_identifier: ToolCallIdentifier,
  tool_name: ToolName, arguments: Mapping[str, object] | str}``. ``arguments`` is copied into
  a read-only ``ImmutableMapping`` on construction, unless it is the text of arguments that
  are not a JSON object. A ``ToolCall`` never enters the graph
  state: the state holds the messages, and the calls are read from them.
- ``tool_calls_in_message(message) -> tuple[ToolCall, ...]``: the ``tool_call`` blocks of a
  message, in order; ``()`` when it has none.

Invariants:
- Tool names are wrapped, not validated: the model may name a tool that does not exist,
  and the tool executor must turn that into an error tool result (self-healing), not a
  crash.
- Only the top-level ``arguments`` mapping is read-only; nested values are those the
  model sent.

This module does NOT parse arguments against a tool's model; ``tools`` does that.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from base_harness.types.identifiers import ToolCallIdentifier, ToolName
from base_harness.types.immutable_mapping import ImmutableMapping
from base_harness.types.messages import ConversationMessage

# ---- Value types ----


@dataclass(frozen=True, slots=True)
class ToolDescription:
    """One tool as a model sees it: its name, what it does and its arguments' schema."""

    name: ToolName
    description: str
    input_schema: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class ToolCall:
    """One tool call requested by the model."""

    tool_call_identifier: ToolCallIdentifier
    tool_name: ToolName
    arguments: Mapping[str, object] | str

    def __post_init__(self) -> None:
        if isinstance(self.arguments, str):
            return

        read_only_arguments = ImmutableMapping(self.arguments)

        # Frozen dataclasses set derived fields through object.__setattr__.
        object.__setattr__(self, "arguments", read_only_arguments)


# ---- Extraction ----


def tool_calls_in_message(message: ConversationMessage) -> tuple[ToolCall, ...]:
    """Return the tool calls of a message, in block order."""
    return tuple(
        ToolCall(block["tool_call_identifier"], block["tool_name"], block["arguments"])
        for block in message["content"]
        if block["type"] == "tool_call"
    )
