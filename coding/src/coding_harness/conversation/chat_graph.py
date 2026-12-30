"""The graph of one chat turn.

Contract
--------
- ``build_chat_graph(dependencies, checkpointer) -> ChatGraph``. Its three steps are
  ``call_model``, ``request_approval`` and ``run_tool``. One rule picks the next step, before the
  first and after each:
  1. the last reply has unanswered calls: ``request_approval`` while the user still has to
     decide about one, else ``run_tool``;
  2. otherwise, the last entry is the model's reply: the turn is over;
  3. otherwise: ``call_model``.
- ``ChatGraph``: the type of the compiled graph.

Because the rule reads only the state, a turn can start or go on from any saved state.

A run needs the library's run context and ``APPROVAL_MODE_KEY`` in its config, and a recursion
limit far above LangGraph's default: every step counts. The budget's call cap ends a turn.

This module does NOT run the graph (``chats`` does) or define the steps (their own modules).
"""

from typing import Final

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from coding_harness.conversation.approval_node import build_approval_node, open_requests
from coding_harness.conversation.chat_dependencies import ChatDependencies
from coding_harness.conversation.chat_state import ChatState, unanswered_calls
from coding_harness.conversation.model_node import build_model_node
from coding_harness.conversation.tool_node import build_tool_node

type ChatGraph = CompiledStateGraph[ChatState, None, ChatState, ChatState]

CALL_MODEL: Final = "call_model"
REQUEST_APPROVAL: Final = "request_approval"
RUN_TOOL: Final = "run_tool"


def build_chat_graph(
    dependencies: ChatDependencies, checkpointer: BaseCheckpointSaver[str]
) -> ChatGraph:
    """Return the compiled graph, saving to ``checkpointer``."""

    def next_step(state: ChatState, config: RunnableConfig) -> str:
        """Return the step that this state asks for."""
        if unanswered_calls(state["entries"]):
            return REQUEST_APPROVAL if open_requests(state, config, dependencies) else RUN_TOOL

        return END if state["entries"][-1]["origin"] == "model" else CALL_MODEL

    graph = StateGraph(ChatState)
    graph.add_node(CALL_MODEL, build_model_node(dependencies))
    graph.add_node(REQUEST_APPROVAL, build_approval_node(dependencies))
    graph.add_node(RUN_TOOL, build_tool_node(dependencies))

    for step in (START, CALL_MODEL, REQUEST_APPROVAL, RUN_TOOL):
        graph.add_conditional_edges(step, next_step, [CALL_MODEL, REQUEST_APPROVAL, RUN_TOOL, END])

    return graph.compile(checkpointer=checkpointer)
