"""The ``request_approval`` step: stops the run until the user has decided.

Contract
--------
- ``open_requests(state, config, dependencies) -> list[ApprovalRequest]``: what the user still has
  to decide about the last reply. The answers in the run's config count as well as those in the
  state.
- ``build_approval_node(dependencies) -> node(state, config) -> dict``. While something is
  undecided, the step interrupts the graph with every open ``ApprovalRequest`` at once. Otherwise
  its update puts the answers of the run's config into the state.

Whoever resumes the graph passes the answers in the config (``run_permissions.py``) and resumes
with ``Command(resume=True)``. The step then runs again and finds nothing left to ask. This works
at any depth: a worker's graph inherits the config, and its interrupt stops the main graph too.
So a decision counts even if the mode was changed in between, and a call that was left out is
asked about again.

This module does NOT decide which calls need approval (``permissions.py``) or enforce a refusal
(``tool_node.py``).
"""

from collections.abc import Callable

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from base_harness.runtime import read_run_context
from loris.conversation.chat_dependencies import ChatDependencies
from loris.conversation.chat_state import ApprovalDecision, ChatState, unanswered_calls
from loris.conversation.permissions import ApprovalRequest, approval_requests
from loris.conversation.run_permissions import read_permissions


def open_requests(
    state: ChatState, config: RunnableConfig, dependencies: ChatDependencies
) -> list[ApprovalRequest]:
    """Return what the user still has to decide about the last reply."""
    calls = unanswered_calls(state["entries"])
    agent_path = read_run_context(config).agent_path

    return approval_requests(
        calls,
        decided=_decisions(state, config),
        tool_names=dependencies.tools,
        permissions=read_permissions(config),
        workspace=dependencies.workspace,
        agent_name=agent_path[-1] if agent_path else "",
    )


def build_approval_node(
    dependencies: ChatDependencies,
) -> Callable[..., dict[str, object]]:
    """Return the step that asks the user."""

    def request_approval(state: ChatState, config: RunnableConfig) -> dict[str, object]:
        """Interrupt the graph while something is undecided."""
        if requests := open_requests(state, config, dependencies):
            interrupt(requests)

        return {"approvals": _decisions(state, config)}

    return request_approval


def _decisions(state: ChatState, config: RunnableConfig) -> dict[str, ApprovalDecision]:
    """Return every answer that is known."""
    return {**state["approvals"], **read_permissions(config).decisions}
