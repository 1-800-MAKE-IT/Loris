"""Integration: an output model whose JSON dump differs from its input survives a whole run.

Contract under test (``tools_node.py``, ``agent_loop.py``): the emitted output is
stored in the state as the model wrote it, then validated again as the result, so an
alias used only for validation works. ``output_json`` keeps an alias and leaves out a
computed field.

The run goes through ``FakeClaudeServer`` with the real SDK.
"""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

from langchain_core.runnables import RunnableConfig
from pydantic import Field, computed_field

from base_harness.agents import AgentDependencies, AgentSettings, ReactAgent
from base_harness.config import HarnessDataModel
from base_harness.testing import FakeClaudeServer, ScriptedPolicy, emit_output_reply

type DependenciesOpener = Callable[..., AbstractAsyncContextManager[AgentDependencies]]
type SettingsFactory = Callable[..., AgentSettings]

EMITTED = {"grandTotal": 3, "skinColour": "red"}


class Basket(HarnessDataModel):
    total: int = Field(alias="grandTotal")
    colour: str = Field(validation_alias="skinColour")

    @computed_field  # type: ignore[prop-decorator]  # mypy does not support this Pydantic pair
    @property
    def is_empty(self) -> bool:
        return self.total == 0


async def test_aliased_and_computed_fields_survive_the_run(
    open_agent_dependencies: DependenciesOpener,
    root_config: RunnableConfig,
    agent_settings: SettingsFactory,
) -> None:
    with FakeClaudeServer(ScriptedPolicy([emit_output_reply(EMITTED)])) as server:
        async with open_agent_dependencies(server) as dependencies:
            agent = ReactAgent(
                agent_settings("counter"), output_model=Basket, dependencies=dependencies
            )
            result = await agent.run("Count the apples.", root_config)

    server.journal.assert_no_failures()
    assert (result.output.total, result.output_json) == (3, {"grandTotal": 3, "colour": "red"})
