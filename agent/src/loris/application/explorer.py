"""The explorer: a cheap subagent that answers questions about the files.

Contract
--------
- ``ExplorerReport``: ``{answer, relevant_files, worklog}``: all that the main conversation gets
  back. The worklog lets the main agent judge how well the answer is supported.
- ``explorer_tool(...) -> DelegationTool``: the ``delegate_to_explorer`` tool. Behind it is an
  agent of the library with ``read_file`` and ``search_files`` only, and with the gate that every
  subagent has (``subagent_gate.py``).

What keeps it safe without approvals: its tools work in a ``RestrictedWorkspace``, which refuses
every file outside the root and every ``.env`` file, and it has no tool that changes anything.

What keeps it cheap: its own model, at most ``_MAXIMUM_MODEL_CALLS`` calls, and the budget of the
turn, which it shares. It is never resumed, so its steps are not stored.

This module does NOT run the explorer (the ``run_tool`` step does).
"""

from typing import Final

from base_harness.agents import (
    AgentDependencies,
    AgentSettings,
    DelegationTool,
    GatedReactAgent,
)
from base_harness.config import HarnessDataModel
from base_harness.models import ModelClient, ModelSettings
from base_harness.observability import EventDispatcher
from base_harness.prompts import PromptLibrary
from base_harness.tools import ToolBindingSettings, ToolRegistry
from base_harness.types import PromptName
from loris.application.subagent_brief import SubagentBrief
from loris.application.subagent_gate import gate_settings
from loris.tools import reading_tool_definitions
from loris.workspace import RestrictedWorkspace, Workspace

_MAXIMUM_MODEL_CALLS: Final = 20

_DESCRIPTION: Final = (
    "it searches and reads the files of the workspace to answer one question, changes nothing, "
    "and returns the answer with the relevant files."
)


class ExplorerReport(HarnessDataModel):
    """What the explorer found."""

    answer: str
    relevant_files: list[str]
    worklog: str


def explorer_tool(
    *,
    model: ModelSettings,
    gate_model: ModelSettings,
    workspace: Workspace,
    model_client: ModelClient,
    prompts: PromptLibrary,
    events: EventDispatcher,
) -> DelegationTool:
    """Return the tool that asks the explorer."""
    definitions = reading_tool_definitions(RestrictedWorkspace(workspace))

    explorer = GatedReactAgent(
        AgentSettings(
            name="explorer",
            description=_DESCRIPTION,
            model=model,
            system_prompt=PromptName("explorer_system"),
            tools=tuple(ToolBindingSettings(name=tool.name) for tool in definitions),
            max_model_calls=_MAXIMUM_MODEL_CALLS,
        ),
        gate_settings(gate_model),
        output_model=ExplorerReport,
        dependencies=AgentDependencies(
            model_client=model_client,
            prompts=prompts,
            tool_registry=ToolRegistry(definitions),
            provided_tool_configurations={},
            skills={},
            events=events,
            git_commit=None,
        ),
        saves_progress=False,
    )

    return DelegationTool(explorer, arguments_model=SubagentBrief)
