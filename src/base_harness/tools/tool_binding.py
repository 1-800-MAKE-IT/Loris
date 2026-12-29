"""Binding tools to an agent: names from the agent's YAML, each with its configuration object.

Contract
--------
Public names:
- ``ToolBindingSettings(HarnessSettings)``: one entry of an agent's ``tools`` list:
  ``name`` (required, a registered tool name) and ``configuration`` (fields of the
  tool's configuration as plain YAML data, default none).
- ``bind_tools(bindings, registry, *, provided_configurations) -> tuple[BoundTool, ...]``:
  for each binding, in order:
  - ``definition = registry.get(binding.name)`` (``ToolNotRegisteredError`` for an
    unknown name);
  - the configuration is the YAML ``configuration`` plus the fields the application provides
    for that tool in ``provided_configurations`` (run-time values such as a database
    path), as one ``validate_settings(..., configuration_model)``. A field that neither
    gives takes the model's default; a ``pydantic.ValidationError`` propagates raw;
  - a field given by both raises ``ConfigurationError("Tool '<name>' gets '<field>' both
    from its YAML and from the application.")``.
  The bound tools come back in binding order. The agent checks that all its tool names
  differ.

Every error here is a setup error raised while the agent is built, never during a run.

This module does NOT register tools (``tool_registry.py``) or run them
(``agent_tool.py``).
"""

from collections.abc import Mapping, Sequence

from pydantic import Field, JsonValue, ValidationError

from base_harness.config import HarnessSettings, validate_settings
from base_harness.errors import ConfigurationError
from base_harness.tools.agent_tool import BoundTool
from base_harness.tools.tool_registry import ToolRegistry
from base_harness.types import ToolName, ToolNameField

# ---- Settings ----


class ToolBindingSettings(HarnessSettings):
    """One entry of an agent's tools list: a registered tool name and its configuration."""

    name: ToolNameField = Field(description="A registered tool name.")
    configuration: dict[str, JsonValue] = Field(
        default_factory=dict, description="Fields of the tool's configuration."
    )


# ---- Binding ----


def bind_tools(
    bindings: Sequence[ToolBindingSettings],
    registry: ToolRegistry,
    *,
    provided_configurations: Mapping[ToolName, Mapping[str, JsonValue]],
) -> tuple[BoundTool, ...]:
    """Bind each named tool to its configuration object, in binding order (see the contract).

    Raises:
        ToolNotRegisteredError: A binding names a tool that is not registered.
        ConfigurationError: The YAML and the application both give one field.
        pydantic.ValidationError: The configuration does not match the tool's model.
    """
    bound_tools: list[BoundTool] = []

    for binding in bindings:
        definition = registry.get(binding.name)
        provided = provided_configurations.get(ToolName(binding.name), {})

        for field in provided:
            if field in binding.configuration:
                raise ConfigurationError(
                    f"Tool '{binding.name}' gets '{field}' both from its YAML and from the "
                    "application."
                )

        try:
            configuration = validate_settings(
                {**binding.configuration, **provided}, definition.configuration_model
            )
        except ValidationError as error:
            error.add_note(f"In the configuration of the tool '{binding.name}'")
            raise

        bound_tools.append(BoundTool(definition, configuration))

    return tuple(bound_tools)
