# The library, package by package

**Job of this folder: the reusable library, `base_harness`.** Each package below does one thing and
has its own README. [`src/README.md`](../README.md) explains how they work together.

Imports go downwards only: a package may import from lower layers, never from its own or a
higher one (the two exceptions are `types` -> `errors` and `tool_library` -> `tools`). Only `models` and
`composition` may import `providers`. `testing` imports only the standard library, and no other
package imports it.

| Layer | Package | What it owns |
|---|---|---|
| 6 | [`composition`](composition/README.md) | `open_harness`: turns settings into opened collaborators and closes them |
| 5 | [`agents`](agents/README.md) | The agent classes, their shared loop, the gate, delegation |
| 4 | [`skills`](skills/README.md) | `SKILL.md` files and the `load_skill` tool |
| 3 | [`models`](models/README.md) | `ModelClient`: the one place a model is called |
| 3 | [`prompts`](prompts/README.md) | Jinja templates and prompt versioning |
| 3 | [`tools`](tools/README.md) | Defining, registering, binding and running tools |
| 3 | [`tool_library`](tool_library/README.md) | The tools the library ships (`sqlite_query`) |
| 2 | [`providers`](providers/README.md) | Translate the library's messages for Claude, OpenAI, DeepSeek and local models; prices |
| 2 | [`observability`](observability/README.md) | Events, the trace, metrics, JSONL, logging |
| 2 | [`runtime`](runtime/README.md) | The run context, overrides and budget carried in `RunnableConfig` |
| 2 | [`checkpointing`](checkpointing/README.md) | Opens the LangGraph saver: none, memory or SQLite |
| 1 | [`config`](config/README.md) | The base settings models and the only YAML loader |
| 0 | [`types`](types/README.md) | Custom types: identifiers, messages, token usage |
| 0 | [`errors`](errors/README.md) | The error catalogue |
| - | [`prompt_templates`](prompt_templates/README.md) | The library's own templates (data) |
| - | [`testing`](testing/README.md) | The fake model server; never imported by the library |

Each package's `__init__.py` docstring lists what it exports. `docs/contracts/` has the exact
API, and changes in the same commit as the code.

## The shortest complete agent

This calls the real model and costs money. Run it from the root of this repository. A real project
loads its agent settings from YAML too, as [the example](https://github.com/1-800-MAKE-IT/base_harness/tree/main/graphs) of `base_harness` does.

```python
"""One agent, start to finish."""

import asyncio
from pathlib import Path

from base_harness.agents import AgentSettings, ReactAgent
from base_harness.checkpointing import CheckpointerKind, CheckpointerSettings
from base_harness.composition import RuntimeSettings, open_harness
from base_harness.config import HarnessDataModel, load_settings
from base_harness.models import ModelSettings
from base_harness.providers import ProviderSettings, ProviderSettingsDocument
from base_harness.runtime import RunBudgetSettings, RunSettings
from base_harness.types import PromptName, ThreadId


class Answer(HarnessDataModel):
    total: int


COUNTER = AgentSettings(
    name="counter",
    description="Counts things.",
    model=ModelSettings(model_identifier="claude-haiku-5-5"),
    system_prompt=PromptName("react_agent_system"),
)
RUNTIME = RuntimeSettings(
    checkpointer=CheckpointerSettings(kind=CheckpointerKind.NONE),
    run_budget=RunBudgetSettings(max_model_calls=5),
)


PROVIDER_FILE = Path(
    "coding/src/coding_harness/configs/providers/anthropic.yaml"
)  # it lists this agent's model
PROVIDER = load_settings(PROVIDER_FILE, ProviderSettingsDocument).provider


async def count(provider: ProviderSettings) -> Answer:
    async with open_harness(
        RUNTIME,
        provider,
        tool_definitions=[],
        provided_tool_configurations={},
        prompt_directories=[],
        skills_directory=None,
        git_commit=None,
    ) as harness:
        agent = ReactAgent(COUNTER, output_model=Answer, dependencies=harness.agent_dependencies)
        config = harness.root_config(thread_id=ThreadId("demo"), run_settings=RunSettings())
        result = await agent.run("How many letters are in 'apple'?", config)

    return result.output


if __name__ == "__main__":
    print(asyncio.run(count(PROVIDER)))
```

The same agent without a real model, which is how to test one:

```python
from base_harness.testing import (
    FakeModelServer,
    ScriptedPolicy,
    WireSurface,
    applied_fake_credentials,
    emit_output_reply,
)

with (
    applied_fake_credentials(),
    FakeModelServer(ScriptedPolicy([emit_output_reply({"total": 5})])) as server,
):
    address = server.base_url_for(WireSurface.ANTHROPIC)
    answer = asyncio.run(count(PROVIDER.model_copy(update={"base_url": address})))

server.journal.assert_no_failures()
assert answer == Answer(total=5)
```

With several agents, `RoutedPolicy` gives each its own script, chosen by a piece of its system
prompt: "You are counter." for this agent, "strict reviewer" for the library's gate verifier.
