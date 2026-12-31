"""The ``request_approval`` step: stops the run until the user has decided.

Contract
--------
- ``open_requests(state, config, dependencies) -> list[ApprovalRequest]``: what the user still has
  to decide about the last reply.
- ``build_approval_node(dependencies) -> node(state, config) -> dict``. While something is
  undecided, the step interrupts the graph with every open ``ApprovalRequest`` at once. Otherwise
  its update puts the answers into the state.

Whoever resumes the graph passes the answers in the config (``run_permissions.py``), by
``question_identifier``, and resumes with ``Command(resume=True)``. The step then runs again and
takes the answers to its own questions. This works at any depth: a worker's graph inherits the
config, and its interrupt stops the main graph too.

An answer is good for its own question only, never for a later call. It counts even if the mode was
changed in between, and a call that was left out is asked about again.

This module does NOT decide which calls need approval (``permissions.py``) or enforce a refusal
(``tool_node.py``).
"""

from collections.abc import Callable

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from base_harness.runtime import read_run_context
from loris.conversation.chat_dependencies import ChatDependencies
from loris.conversation.chat_state import ApprovalDecision, ChatState, unanswered_calls
from loris.conversation.permissions import (
    ApprovalRequest,
    approval_requests,
    question_identifier,
)
from loris.conversation.run_permissions import read_permissions


def open_requests(
    state: ChatState, config: RunnableConfig, dependencies: ChatDependencies
) -> list[ApprovalRequest]:
    """Return what the user still has to decide about the last reply."""
    agent_path = read_run_context(config).agent_path

    return approval_requests(
        unanswered_calls(state["entries"]),
        decided=state["approvals"],
        tool_names=dependencies.tools,
        permissions=read_permissions(config),
        workspace=dependencies.workspace,
        agent_name=agent_path[-1] if len(agent_path) > 1 else "",
        asking_step=_step_of(config),
    )


def build_approval_node(
    dependencies: ChatDependencies,
) -> Callable[..., dict[str, object]]:
    """Return the step that asks the user."""

    def request_approval(state: ChatState, config: RunnableConfig) -> dict[str, object]:
        """Interrupt the graph while something is undecided."""
        decisions = read_permissions(config).decisions
        answers: dict[str, ApprovalDecision] = {
            call.tool_call_identifier: decisions[question]
            for call in unanswered_calls(state["entries"])
            if (question := question_identifier(_step_of(config), call)) in decisions
        }
        approvals = {**state["approvals"], **answers}
        decided = ChatState(**{**state, "approvals": approvals})

        if requests := open_requests(decided, config, dependencies):
            interrupt(requests)

        return {"approvals": approvals}

    return request_approval


def _step_of(config: RunnableConfig) -> str:
    """Return LangGraph's name for the running step, the same when it runs again."""
    return str(config["configurable"]["checkpoint_ns"])
