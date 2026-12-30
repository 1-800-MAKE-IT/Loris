"""The ``call_model`` step: one call of the main model.

Contract
--------
``build_model_node(dependencies) -> async node(state, config) -> dict``. The step sends the
chat's system prompt, the tools and ``messages_for_model(state)``. Each piece of text goes to the
custom stream as a ``TextPiece`` while it arrives. The update:
- ``entries``: the reply. Two kinds of reply are not kept, and a note to the model takes their
  place, so that the turn goes on:
  - one that was cut off at the output limit, whose tool calls may be incomplete;
  - one with neither text nor a tool call, which the vendors refuse to get back;
- ``context_tokens``: the size of this request and its reply;
- ``approvals``: empty, because decisions belong to one reply;
- ``estimated_cost``: grown by what the call cost.

Errors: every other failed call propagates and ends the turn with the state unchanged: no
connection, a refusal, a cap of the budget, which also limits the notes above.

This module does NOT run tools or decide what comes next (``chat_graph.py``).
"""

from collections.abc import Awaitable, Callable
from typing import Final

from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer

from base_harness.errors import ModelOutputTruncatedError
from base_harness.models import ModelRequest
from base_harness.observability import EventScope
from base_harness.runtime import read_run_context
from coding_harness.conversation.chat_dependencies import ChatDependencies
from coding_harness.conversation.chat_state import ChatEntry, ChatState, harness_entry
from coding_harness.conversation.model_view import messages_for_model
from coding_harness.conversation.progress import TextPiece

CUT_OFF_NOTE: Final = (
    "Your last reply passed the output limit of {max_tokens} tokens and was discarded, tool "
    "calls included. Continue in smaller steps."
)
EMPTY_REPLY_NOTE: Final = "Your last reply was empty. Continue, or say that you are done."


def build_model_node(
    dependencies: ChatDependencies,
) -> Callable[..., Awaitable[dict[str, object]]]:
    """Return the step that calls the main model."""
    settings = dependencies.model_settings
    tool_descriptions = dependencies.tool_descriptions

    async def call_model(state: ChatState, config: RunnableConfig) -> dict[str, object]:
        """Call the model once and return the update."""
        context = read_run_context(config)
        cost_before = context.budget.estimated_cost
        write = get_stream_writer()
        update: dict[str, object] = {"approvals": {}}

        try:
            response = await dependencies.model_client.call(
                ModelRequest(
                    scope=EventScope(context.thread_id, context.run_identifier, context.agent_path),
                    settings=settings,
                    system_prompt=state["system_prompt"],
                    messages=messages_for_model(state),
                    tools=tool_descriptions,
                    budget=context.budget,
                    on_text=lambda text: write(TextPiece(text)),
                )
            )
        except ModelOutputTruncatedError:
            entry = harness_entry(CUT_OFF_NOTE.format(max_tokens=settings.max_tokens))
        else:
            usage = response.usage
            update["context_tokens"] = usage.total_input_tokens + usage.output_tokens
            entry = (
                ChatEntry(origin="model", message=response.message)
                if response.message["content"]
                else harness_entry(EMPTY_REPLY_NOTE)
            )

        cost = context.budget.estimated_cost - cost_before

        return {**update, "entries": [entry], "estimated_cost": state["estimated_cost"] + cost}

    return call_model
