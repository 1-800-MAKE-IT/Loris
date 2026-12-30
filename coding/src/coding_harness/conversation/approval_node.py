"""The ``request_approval`` step: stops the turn until the user has decided.

Contract
--------
``build_approval_node(dependencies) -> node(state, config) -> dict``. When calls of the last
reply need approval and have no decision, the step interrupts the graph with their
``ApprovalRequest``s, all at once. The update is always empty.

The answer does not come back through the interrupt. Whoever resumes the graph writes the
decisions to the state, ``Command(resume=True, update={"approvals": ...})``, and this step then
finds nothing left to ask. So a decision counts even if the mode was changed in between, and a
call that was left out is asked about again.

This module does NOT decide which calls need approval (``permissions.py``) or enforce a refusal
(``tool_node.py``).
"""

from collections.abc import Callable

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from coding_harness.conversation.chat_dependencies import ChatDependencies
from coding_harness.conversation.chat_state import ChatState, unanswered_calls
from coding_harness.conversation.permissions import (
    ApprovalRequest,
    approval_requests,
    read_approval_mode,
)


def open_requests(
    state: ChatState, config: RunnableConfig, dependencies: ChatDependencies
) -> list[ApprovalRequest]:
    """Return what the user still has to decide about the last reply."""
    return approval_requests(
        unanswered_calls(state["entries"]),
        decided=state["approvals"],
        tool_names=dependencies.tools,
        mode=read_approval_mode(config),
        workspace=dependencies.workspace,
        allowed_commands=state["allowed_commands"],
    )


def build_approval_node(
    dependencies: ChatDependencies,
) -> Callable[..., dict[str, object]]:
    """Return the step that asks the user."""

    def request_approval(state: ChatState, config: RunnableConfig) -> dict[str, object]:
        """Interrupt the graph while something is undecided."""
        requests = open_requests(state, config, dependencies)

        if requests:
            interrupt(requests)

        return {}

    return request_approval
