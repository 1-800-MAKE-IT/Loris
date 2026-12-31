"""``ChatDependencies``: what the steps of a chat work with, built once by the application.

Contract
--------
A frozen, slotted dataclass:
- ``model_client: ModelClient`` and ``model_settings: ModelSettings``: the main model;
- ``tools: Mapping[ToolName, AgentTool]``: every tool by its name;
- ``workspace: Workspace``: the one the tools work in; approvals judge paths by it;
- ``events: EventDispatcher``: the library's logging and traces;
- ``compaction_request: str``: how the model is asked for a summary;
- ``compact_at_tokens: int``: the size at which a conversation is shortened;
- ``reviewer: Reviewer | None``: who judges the finished work of a subagent. Without one, as for
  the main agent, the work is over when the model says so;
- ``maximum_replies: int | None``: a subagent stops, unfinished, after this many replies. The
  main agent has only the cap of its turn's budget;
- ``tool_descriptions`` (property): what the model is told about the tools, sorted by name. The
  order must never change within a chat, because the model's cache covers it;
- ``model_request(state, context, *, messages, on_text=None) -> ModelRequest``: a call of the
  main model. Every call of a chat has the same prompt and tools, so all share one cache.
- ``event_scope(context)``: who an event of the run in ``context`` belongs to.

Invariant: immutable; the steps only read it.

This module does NOT build any of them (``application`` does).
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from base_harness.models import ModelClient, ModelRequest, ModelSettings
from base_harness.observability import EventDispatcher, EventScope
from base_harness.runtime import RunContext
from base_harness.tools import AgentTool
from base_harness.types import ConversationMessage, ToolDescription, ToolName
from loris.conversation.chat_state import ChatState
from loris.conversation.review_node import Reviewer
from loris.workspace import Workspace


@dataclass(frozen=True, slots=True)
class ChatDependencies:
    """The collaborators of a chat's steps."""

    model_client: ModelClient
    model_settings: ModelSettings
    tools: Mapping[ToolName, AgentTool]
    workspace: Workspace
    events: EventDispatcher
    compaction_request: str
    compact_at_tokens: int
    reviewer: Reviewer | None = None
    maximum_replies: int | None = None

    @property
    def tool_descriptions(self) -> tuple[ToolDescription, ...]:
        """What the model is told about the tools, sorted by name."""
        return tuple(self.tools[name].tool_description for name in sorted(self.tools))

    def model_request(
        self,
        state: ChatState,
        context: RunContext,
        *,
        messages: tuple[ConversationMessage, ...],
        on_text: Callable[[str], None] | None = None,
    ) -> ModelRequest:
        """Return a request that sends ``messages`` to the main model."""
        return ModelRequest(
            scope=event_scope(context),
            settings=self.model_settings,
            system_prompt=state["system_prompt"],
            messages=messages,
            tools=self.tool_descriptions,
            budget=context.budget,
            on_text=on_text,
        )


def event_scope(context: RunContext) -> EventScope:
    """Return the scope of the events of this run."""
    return EventScope(context.thread_id, context.run_identifier, context.agent_path)
