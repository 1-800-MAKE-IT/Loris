"""The agents of Loris: the main agent, and the two subagents it can hand work to.

Contract
--------
- ``main_dependencies(settings, *, own_tools, workspace, skills, model_client, prompts, events)
  -> ChatDependencies``: what the main agent works with. It has ``own_tools``,
  ``delegate_to_explorer`` and ``delegate_to_worker``.
- ``async system_prompt(name, prompts, workspace, skills) -> str``: the prompt template ``name``,
  for this workspace and day.

Who has what:
- the main agent and the worker run the same graph, with the same model and ``own_tools``;
- the worker has no subagents, so work is handed over once and never further;
- every subagent has the gate of ``subagent_gate.py``, and no setting turns it off. The main agent
  has none.

This module does NOT open a provider, a chat or a file (``loris.py`` does).
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from functools import partial

from base_harness.models import ModelClient
from base_harness.observability import EventDispatcher
from base_harness.prompts import PromptLibrary
from base_harness.skills import Skill, skills_index_text
from base_harness.tools import AgentTool
from base_harness.types import PromptName, SkillName
from loris.application.explorer import explorer_tool
from loris.application.loris_settings import LorisSettings
from loris.application.project_context import project_context
from loris.application.subagent_gate import subagent_reviewer
from loris.application.worker import WORKER_DESCRIPTION, WORKER_NAME, WorkerTool
from loris.conversation import ChatDependencies
from loris.workspace import Workspace


def main_dependencies(
    settings: LorisSettings,
    *,
    own_tools: Sequence[AgentTool],
    workspace: Workspace,
    skills: Mapping[SkillName, Skill],
    model_client: ModelClient,
    prompts: PromptLibrary,
    events: EventDispatcher,
) -> ChatDependencies:
    """Return what the main agent works with, its subagents included."""
    # ---- 1. The worker: the same graph, with tools of its own and a gate ----
    alone = ChatDependencies(
        model_client=model_client,
        model_settings=settings.main_model,
        tools={tool.name: tool for tool in own_tools},
        workspace=workspace,
        events=events,
        compaction_request=prompts.render(PromptName("compaction_request"), {}).text,
        compact_at_tokens=settings.compact_at_tokens,
    )
    reviewer = subagent_reviewer(
        settings.gate_model,
        name=WORKER_NAME,
        description=WORKER_DESCRIPTION,
        model_client=model_client,
        prompts=prompts,
        events=events,
    )
    worker = WorkerTool(
        alone,
        reviewer=reviewer,
        maximum_replies=settings.worker_max_replies,
        system_prompt=partial(system_prompt, "worker_system", prompts, workspace, skills),
    )

    # ---- 2. The main agent: it can also hand work over ----
    explorer = explorer_tool(
        model=settings.explorer_model,
        gate_model=settings.gate_model,
        workspace=workspace,
        model_client=model_client,
        prompts=prompts,
        events=events,
    )
    subagents: list[AgentTool] = [explorer, worker]
    return replace(alone, tools={**alone.tools, **{tool.name: tool for tool in subagents}})


async def system_prompt(
    name: str, prompts: PromptLibrary, workspace: Workspace, skills: Mapping[SkillName, Skill]
) -> str:
    """Return the prompt of the main agent or the worker, for this workspace and day."""
    variables = {
        **await project_context(workspace),
        "skills_index": skills_index_text(tuple(skills.values())),
    }

    return prompts.render(PromptName(name), variables).text
