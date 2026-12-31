"""The ``run_tool`` step: runs one tool call.

Contract
--------
``build_tool_node(dependencies) -> async node(state, config) -> dict``. The step takes the first
call of the last reply that has no result.
- A call the user refused does not run; its result says so, with the user's words.
  ``refusal_text(decision)`` is that text.
- A call that ``refusal_reason`` forbids does not run, whoever approved it.
- Any other call runs through the library's ``execute_tool_calls``, which answers bad arguments,
  an unknown tool and an expected failure with an error the model can act on.

The update is the result's entry, and ``estimated_cost`` grown by what the call cost: a subagent
calls models. ``ToolStarted`` and ``ToolFinished`` go to the custom stream. A call that does not
run gives a ``ToolCallCompleted`` event without a start, so that a trace can show it.

One call per step, so each result is saved before the next call starts and a crash can lose only
the call that was running.

Errors: an unexpected exception of a tool propagates and ends the turn. The call then has no
result, which ``chats`` repairs before the next message.

This module does NOT ask for approval: the graph comes here only when nothing is undecided.
"""

import time
from collections.abc import Awaitable, Callable

from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer

from base_harness.observability import ToolCallCompleted
from base_harness.runtime import read_run_context
from base_harness.tools import execute_tool_calls
from loris.conversation.chat_dependencies import ChatDependencies, event_scope
from loris.conversation.chat_state import (
    ApprovalDecision,
    ChatState,
    tool_result_entry,
    unanswered_calls,
)
from loris.conversation.permissions import refusal_reason
from loris.conversation.progress import ToolFinished, ToolStarted
from loris.conversation.run_permissions import read_permissions


def build_tool_node(
    dependencies: ChatDependencies,
) -> Callable[..., Awaitable[dict[str, object]]]:
    """Return the step that runs one tool call."""

    async def run_tool(state: ChatState, config: RunnableConfig) -> dict[str, object]:
        """Run the next call and return its result."""
        call = unanswered_calls(state["entries"])[0]
        decision = state["approvals"].get(call.tool_call_identifier)
        write = get_stream_writer()

        # ---- 1. Refused: the call does not run ----
        refusal = refusal_reason(
            call, mode=read_permissions(config).mode, workspace=dependencies.workspace
        )

        if refusal is None and decision is not None and not decision["approved"]:
            refusal = refusal_text(decision)

        context = read_run_context(config)

        if refusal is not None:
            dependencies.events.emit(
                ToolCallCompleted(
                    scope=event_scope(context),
                    occurred_at=time.time(),
                    tool_name=call.tool_name,
                    tool_call_identifier=call.tool_call_identifier,
                    succeeded=False,
                    duration_seconds=0.0,
                    output_preview=dependencies.events.preview(refusal),
                )
            )
            write(ToolFinished(call, refusal, is_error=True, duration_seconds=0.0))

            return {"entries": [tool_result_entry(call, refusal, is_error=True)]}

        # ---- 2. The call ----
        cost_before = context.budget.estimated_cost
        started_at = time.perf_counter()
        write(ToolStarted(call))

        [result] = await execute_tool_calls(
            [call],
            dependencies.tools,
            config=config,
            events=dependencies.events,
            scope=event_scope(context),
        )

        # ---- 3. Its result ----
        content, is_error = result["content"], result["is_error"]
        duration_seconds = time.perf_counter() - started_at
        write(ToolFinished(call, content, is_error, duration_seconds))

        cost = context.budget.estimated_cost - cost_before

        return {
            "entries": [tool_result_entry(call, content, is_error=is_error)],
            "estimated_cost": state["estimated_cost"] + cost,
        }

    return run_tool


def refusal_text(decision: ApprovalDecision) -> str:
    """Return what the model is told about a refused call."""
    feedback = f" They said: {decision['feedback']}" if decision["feedback"] else ""

    return f"The user refused this call, so it did not run.{feedback}"
