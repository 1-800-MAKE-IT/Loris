"""The graph of one chat turn.

Contract
--------
- ``build_chat_graph(dependencies, checkpointer) -> ChatGraph``. A ``checkpointer`` of ``None`` is
  for a graph that runs inside a step of another one, and saves with it. The steps are
  ``call_model``, ``request_approval``, ``run_tool``, ``compact`` and ``review``. One rule
  picks the next step, before the first and after each:
  1. the last reply has unanswered calls: ``request_approval`` while the user still has to
     decide about one, else ``run_tool``;
  2. the turn is over, by ``is_turn_over``: ``review`` first when there is a reviewer who has not
     seen the work;
  3. a subagent that used its ``maximum_replies`` stops there;
  4. otherwise the model is next: ``compact`` first when the conversation is over the
     ``compact_at_tokens`` of the run, else ``call_model``. After a summary it is always
     ``call_model``, so shortening can never repeat without progress.
- ``ChatGraph``: the type of the compiled graph.

Because the rule reads only the state, a turn can start or go on from any saved state.

A run needs the library's run context and ``RunPermissions`` in its config, and a recursion
limit far above LangGraph's default: every step counts. The budget's call cap ends a turn.

This module does NOT run the graph (``chats`` does) or define the steps (their own modules).
"""

from typing import Any, Final

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from loris.conversation.approval_node import build_approval_node, open_requests
from loris.conversation.chat_dependencies import ChatDependencies
from loris.conversation.chat_state import (
    ChatState,
    is_turn_over,
    unanswered_calls,
)
from loris.conversation.compaction_node import build_compaction_node
from loris.conversation.model_node import build_model_node
from loris.conversation.model_view import context_size
from loris.conversation.review_node import build_review_node
from loris.conversation.run_permissions import read_permissions
from loris.conversation.tool_node import build_tool_node

type ChatGraph = CompiledStateGraph[ChatState, None, ChatState, ChatState]

CALL_MODEL: Final = "call_model"
REQUEST_APPROVAL: Final = "request_approval"
RUN_TOOL: Final = "run_tool"
COMPACT: Final = "compact"
REVIEW: Final = "review"


def build_chat_graph(
    dependencies: ChatDependencies, checkpointer: BaseCheckpointSaver[str] | None
) -> ChatGraph:
    """Return the compiled graph, saving to ``checkpointer``."""
    reviewer, maximum_replies = dependencies.reviewer, dependencies.maximum_replies

    def next_step(state: ChatState, config: RunnableConfig) -> str:
        """Return the step that this state asks for."""
        if unanswered_calls(state["entries"]):
            return REQUEST_APPROVAL if open_requests(state, config, dependencies) else RUN_TOOL

        if is_turn_over(state["entries"]):
            return REVIEW if reviewer is not None and state.get("review") is None else END

        if maximum_replies is not None and state["replies"] >= maximum_replies:
            return END

        limit = read_permissions(config).compact_at_tokens
        is_too_long = limit is not None and context_size(state) > limit
        was_shortened = state["entries"][-1]["origin"] == "summary"

        return COMPACT if is_too_long and not was_shortened else CALL_MODEL

    steps: dict[str, Any] = {
        CALL_MODEL: build_model_node(dependencies),
        REQUEST_APPROVAL: build_approval_node(dependencies),
        RUN_TOOL: build_tool_node(dependencies),
        COMPACT: build_compaction_node(dependencies),
    }

    if reviewer is not None:
        steps[REVIEW] = build_review_node(reviewer)

    graph = StateGraph(ChatState)

    for name, step in steps.items():
        graph.add_node(name, step)

    for name in (START, *steps):
        graph.add_conditional_edges(name, next_step, [*steps, END])

    return graph.compile(checkpointer=checkpointer)
