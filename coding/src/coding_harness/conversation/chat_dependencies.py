"""``ChatDependencies``: what the steps of a chat work with, built once by the application.

Contract
--------
A frozen, slotted dataclass:
- ``model_client: ModelClient`` and ``model_settings: ModelSettings``: the main model;
- ``tools: Mapping[ToolName, AgentTool]``: every tool by its name;
- ``workspace: Workspace``: the one the tools work in; approvals judge paths by it;
- ``events: EventDispatcher``: the library's logging and traces;
- ``tool_descriptions`` (property): what the model is told about the tools, sorted by name. The
  order must never change within a chat, because the model's cache covers it.

Invariant: immutable; the steps only read it.

This module does NOT build any of them (``application`` does).
"""

from collections.abc import Mapping
from dataclasses import dataclass

from base_harness.models import ModelClient, ModelSettings
from base_harness.observability import EventDispatcher
from base_harness.tools import AgentTool
from base_harness.types import ToolDescription, ToolName
from coding_harness.workspace import Workspace


@dataclass(frozen=True, slots=True)
class ChatDependencies:
    """The collaborators of a chat's steps."""

    model_client: ModelClient
    model_settings: ModelSettings
    tools: Mapping[ToolName, AgentTool]
    workspace: Workspace
    events: EventDispatcher

    @property
    def tool_descriptions(self) -> tuple[ToolDescription, ...]:
        """What the model is told about the tools, sorted by name."""
        return tuple(self.tools[name].tool_description for name in sorted(self.tools))
