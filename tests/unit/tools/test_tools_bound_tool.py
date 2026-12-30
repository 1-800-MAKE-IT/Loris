"""Unit tests for ``BoundTool.invoke`` and the argument feedback it returns.

Contract under test
-------------------
- Invalid arguments give ``ToolOutcome(<feedback>, is_error=True)``: the header, one
  ``- <loc>: <msg>`` line per error, then the footer. Nothing is coerced (``"3"`` is not
  an int).
- Arguments that are not a JSON object arrive as text, and get feedback too.
- A nested error is located with dots, and an error of the whole model as ``(root)``.
- A plain function runs in a worker thread (``asyncio.to_thread``) and an ``async def``
  function is awaited on the event loop's thread; success gives
  ``ToolOutcome(<text>, is_error=False)``. The arguments are an ``ImmutableMapping``,
  as ``ToolCall.arguments`` always is.
- A ``ToolExecutionError`` gives an error outcome holding its message, and its hint if any.
- A result that is not text raises ``ToolError``, which ends the run.
- A non-recoverable error propagates: a ``ValueError`` and a ``ConfigurationError`` (a
  ``HarnessError`` that is not ``recoverable_by_model``).

The test tools report which thread they ran on; pytest runs the event loop on the main
thread.
"""

import threading
from collections.abc import Awaitable, Callable
from typing import Self

import pytest
from langchain_core.runnables import RunnableConfig
from pydantic import Field, model_validator

from base_harness.config import HarnessDataModel
from base_harness.errors import ConfigurationError, ToolError, ToolExecutionError
from base_harness.tools import (
    BoundTool,
    NoConfiguration,
    ToolDefinition,
    ToolOutcome,
    validate_tool_arguments,
)
from base_harness.types import ImmutableMapping, ToolName

CONFIG = RunnableConfig()


# ---- Test tools ----


class NameArguments(HarnessDataModel):
    name: str = Field(description="A name.")
    count: int = Field(default=1, description="How many.")


type ProbeFunction = Callable[[NameArguments, NoConfiguration], str | Awaitable[str]]


def bound(function: ProbeFunction) -> BoundTool:
    definition = ToolDefinition(
        name=ToolName("probe"),
        description="A probe.",
        arguments_model=NameArguments,
        configuration_model=NoConfiguration,
        function=function,
    )
    return BoundTool(definition, NoConfiguration())


def thread_kind() -> str:
    return "main" if threading.current_thread() is threading.main_thread() else "worker"


def sync_probe(arguments: NameArguments, configuration: NoConfiguration) -> str:
    return f"{arguments.name} ran in the {thread_kind()} thread"


async def async_probe(arguments: NameArguments, configuration: NoConfiguration) -> str:
    return f"{arguments.name} ran in the {thread_kind()} thread"


def wrapped_async_probe(arguments: NameArguments, configuration: NoConfiguration) -> Awaitable[str]:
    return async_probe(arguments, configuration)


# ---- Tests ----


async def test_invalid_arguments_give_the_feedback_outcome() -> None:
    outcome = await bound(sync_probe).invoke({"name": 5, "count": "3", "nickname": "Ada"}, CONFIG)

    assert outcome == ToolOutcome(
        "The arguments are invalid:\n"
        "- name: Input should be a valid string\n"
        "- count: Input should be a valid integer\n"
        "- nickname: Extra inputs are not permitted\n"
        "Fix them and call the tool again.",
        is_error=True,
    )


@pytest.mark.parametrize(
    ("function", "thread"),
    [
        (sync_probe, "worker"),
        (async_probe, "main"),
        (wrapped_async_probe, "main"),
    ],
    ids=["sync", "async", "wrapped_async"],
)
async def test_sync_function_runs_in_a_thread_and_async_one_is_awaited(
    function: ProbeFunction, thread: str
) -> None:
    outcome = await bound(function).invoke(ImmutableMapping({"name": "Ada"}), CONFIG)

    assert outcome == ToolOutcome(f"Ada ran in the {thread} thread", is_error=False)


@pytest.mark.parametrize(
    ("hint", "text"),
    [("Try again later.", "It is down. Hint: Try again later."), ("", "It is down.")],
    ids=["hint", "no_hint"],
)
async def test_tool_execution_error_gives_an_error_outcome(hint: str, text: str) -> None:
    def failing_probe(arguments: NameArguments, configuration: NoConfiguration) -> str:
        raise ToolExecutionError("It is down.", hint=hint)

    outcome = await bound(failing_probe).invoke({"name": "Ada"}, CONFIG)

    assert outcome == ToolOutcome(text, is_error=True)


@pytest.mark.parametrize("arguments", ['{"name": "Ada",}', "[1]", ""])
async def test_arguments_that_are_not_an_object_give_feedback(arguments: str) -> None:
    outcome = await bound(sync_probe).invoke(arguments, CONFIG)

    assert outcome.is_error
    assert outcome.content.startswith("The arguments are invalid:\n- (root): ")


async def test_a_result_that_is_not_text_raises() -> None:
    def forgetful_probe(arguments: NameArguments, configuration: NoConfiguration) -> str:
        return None  # type: ignore[return-value]

    with pytest.raises(ToolError, match=r"Tool 'probe' returned NoneType, not text\."):
        await bound(forgetful_probe).invoke({"name": "Ada"}, CONFIG)


@pytest.mark.parametrize(
    "error",
    [ValueError("a bug in the tool"), ConfigurationError("The tool is set up wrong.")],
    ids=["value_error", "configuration_error"],
)
async def test_non_recoverable_error_propagates(error: Exception) -> None:
    def broken_probe(arguments: NameArguments, configuration: NoConfiguration) -> str:
        raise error

    with pytest.raises(type(error)) as raised:
        await bound(broken_probe).invoke({"name": "Ada"}, CONFIG)

    assert raised.value is error


class Row(HarnessDataModel):
    name: str


class Table(HarnessDataModel):
    rows: tuple[Row, ...]

    @model_validator(mode="after")
    def _require_rows(self) -> Self:
        if not self.rows:
            raise ValueError("Give at least one row.")

        return self


@pytest.mark.parametrize(
    ("arguments", "expected_line"),
    [
        ({"rows": [{"name": 5}]}, "- rows.0.name: Input should be a valid string"),
        ({"rows": []}, "- (root): Value error, Give at least one row."),
    ],
)
def test_nested_and_whole_model_errors_are_located(
    arguments: dict[str, object], expected_line: str
) -> None:
    assert expected_line in str(validate_tool_arguments(arguments, Table))
