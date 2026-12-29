"""Unit tests for ``ToolRegistry`` and ``bind_tools``.

Contract under test
-------------------
- A definition rejects an invalid tool name.
- A registry rejects a repeated name with ``DuplicateToolError``.
- ``get`` of an unknown name raises ``ToolNotRegisteredError``, with the sorted
  registered names in its ``registered_tool_names`` detail.
- The YAML fields and the fields the application provides make one configuration; a tool
  with neither gets its model's defaults, and the tools come back in binding order.
- A field given by both raises ``ConfigurationError``.
- A configuration that does not match the model raises the raw
  ``pydantic.ValidationError``.

The configuration a bound tool received is observed through its output: the test tool
greets with its configured greeting.
"""

import dataclasses

import pytest
from langchain_core.runnables import RunnableConfig
from pydantic import Field, ValidationError

from base_harness.config import HarnessDataModel, HarnessSettings, validate_yaml_text
from base_harness.errors import ConfigurationError, DuplicateToolError, ToolNotRegisteredError
from base_harness.tools import (
    ToolBindingSettings,
    ToolDefinition,
    ToolRegistry,
    bind_tools,
)
from base_harness.types import ToolName

GREET = ToolName("greet")
FAREWELL = ToolName("farewell")


# ---- Test tool ----


class GreetingArguments(HarnessDataModel):
    name: str = Field(description="Who to greet.")


class GreetingConfiguration(HarnessSettings):
    greeting: str = Field(default="Hello", description="The greeting word.")
    ending: str = Field(default="!", description="The last character.")


def greet(arguments: GreetingArguments, configuration: GreetingConfiguration) -> str:
    return f"{configuration.greeting}, {arguments.name}{configuration.ending}"


GREET_TOOL = ToolDefinition(
    name=GREET,
    description="Greet someone.",
    arguments_model=GreetingArguments,
    configuration_model=GreetingConfiguration,
    function=greet,
)
REGISTRY = ToolRegistry([GREET_TOOL, dataclasses.replace(GREET_TOOL, name=FAREWELL)])


# ---- Registry ----


def test_duplicate_registration_raises() -> None:
    with pytest.raises(DuplicateToolError, match=r"Tool 'greet' is registered twice\."):
        ToolRegistry([GREET_TOOL, GREET_TOOL])


def test_a_definition_with_an_invalid_name_raises() -> None:
    with pytest.raises(ConfigurationError, match="Invalid tool name"):
        dataclasses.replace(GREET_TOOL, name=ToolName("Greet-Someone"))


def test_unknown_name_raises_tool_not_registered() -> None:
    with pytest.raises(
        ToolNotRegisteredError, match=r"Tool 'missing' is not registered\."
    ) as raised:
        REGISTRY.get("missing")

    assert raised.value.details == {"registered_tool_names": "farewell, greet"}


# ---- Binding ----


async def test_yaml_and_provided_fields_make_one_configuration_in_binding_order() -> None:
    greet_binding = validate_yaml_text(
        "name: greet\nconfiguration:\n  greeting: Hi\n", ToolBindingSettings
    )
    bindings = [greet_binding, ToolBindingSettings(name=FAREWELL)]

    bound_tools = bind_tools(bindings, REGISTRY, provided_configurations={GREET: {"ending": "?"}})

    outcomes = [await tool.invoke({"name": "Ada"}, RunnableConfig()) for tool in bound_tools]
    assert [outcome.content for outcome in outcomes] == ["Hi, Ada?", "Hello, Ada!"]


def test_a_field_given_twice_raises() -> None:
    binding = ToolBindingSettings(name=GREET, configuration={"greeting": "Hi"})

    with pytest.raises(ConfigurationError, match="Tool 'greet' gets 'greeting' both"):
        bind_tools([binding], REGISTRY, provided_configurations={GREET: {"greeting": "Hey"}})


def test_bad_yaml_configuration_raises_validation_error() -> None:
    binding = validate_yaml_text(
        "name: greet\nconfiguration:\n  greeting: 5\n", ToolBindingSettings
    )

    with pytest.raises(ValidationError, match="greeting") as raised:
        bind_tools([binding], REGISTRY, provided_configurations={})

    assert raised.value.__notes__ == ["In the configuration of the tool 'greet'"]
