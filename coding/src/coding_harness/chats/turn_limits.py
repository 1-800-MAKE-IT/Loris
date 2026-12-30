"""The caps of one turn, and the run config that carries them.

Contract
--------
- ``TurnLimits(run_settings, budget)``: a frozen, slotted dataclass: the library's run settings,
  and the caps on model calls, tokens and cost.
- ``new_turn_config(chat_identifier, limits) -> RunnableConfig``: a config with caps that nothing
  has used yet. One turn keeps one config, its approvals included, so answering a question never
  refills the caps.

LangGraph's own limit on steps is set far out of reach: a turn takes a few steps per model call,
and the budget caps those.

This module does NOT enforce the caps (the library's model client does).
"""

from dataclasses import dataclass
from typing import Final

from langchain_core.runnables import RunnableConfig

from base_harness.runtime import (
    RunBudgetSettings,
    RunSettings,
    build_root_runnable_config,
    child_runnable_config,
)
from base_harness.types import AgentName, ThreadId

_AGENT_NAME: Final = AgentName("coding_agent")
_RECURSION_LIMIT: Final = 10_000


@dataclass(frozen=True, slots=True)
class TurnLimits:
    """The caps of one turn."""

    run_settings: RunSettings
    budget: RunBudgetSettings


def new_turn_config(chat_identifier: str, limits: TurnLimits) -> RunnableConfig:
    """Return the config of a new turn."""
    root = build_root_runnable_config(
        thread_id=ThreadId(chat_identifier),
        run_settings=limits.run_settings,
        budget_settings=limits.budget,
        recursion_limit=_RECURSION_LIMIT,
    )

    return child_runnable_config(root, agent_name=_AGENT_NAME, recursion_limit=_RECURSION_LIMIT)
