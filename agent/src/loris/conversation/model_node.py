"""The ``call_model`` step: one call of the main model.

Contract
--------
``build_model_node(dependencies) -> async node(state, config) -> dict``. The step sends the
chat's system prompt, the tools and ``messages_for_model(state)``. Each piece of text goes to the
custom stream as a ``TextPiece`` while it arrives. The update:
- ``entries``: the reply. A tool call whose identifier was used before gets a new one, because
  approvals and results are kept by it, and not every server makes them unique. Two kinds of
  reply are not kept, and a note to the model takes their place, so that the turn goes on:
  - one that was cut off at the output limit, whose tool calls may be incomplete;
  - one with neither text nor a tool call, which the vendors refuse to get back;
- ``context_tokens``: the size of this request and its reply;
- ``approvals``: empty, because decisions belong to one reply;
- ``replies``: one more;
- ``estimated_cost``: grown by what the call cost.

Errors: every other failed call propagates and ends the turn with the state unchanged: no
connection, a refusal, a cap of the budget, which also limits the notes above.

This module does NOT run tools or decide what comes next (``chat_graph.py``).
"""

from collections.abc import Awaitable, Callable, Sequence
from typing import Final
from uuid import uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.config import get_stream_writer

from base_harness.errors import ModelOutputTruncatedError
from base_harness.runtime import read_run_context
from base_harness.types import (
    AssistantMessage,
    NativeReply,
    TextBlock,
    ToolCallBlock,
    ToolCallIdentifier,
    tool_calls_in_message,
)
from loris.conversation.chat_dependencies import ChatDependencies
from loris.conversation.chat_state import ChatEntry, ChatState, harness_entry
from loris.conversation.model_view import messages_for_model
from loris.conversation.progress import TextPiece

CUT_OFF_NOTE: Final = (
    "Your last reply passed the output limit of {max_tokens} tokens and was discarded, tool "
    "calls included. Continue in smaller steps."
)
EMPTY_REPLY_NOTE: Final = "Your last reply was empty. Continue, or say that you are done."


def build_model_node(
    dependencies: ChatDependencies,
) -> Callable[..., Awaitable[dict[str, object]]]:
    """Return the step that calls the main model."""
    max_tokens = dependencies.model_settings.max_tokens

    async def call_model(state: ChatState, config: RunnableConfig) -> dict[str, object]:
        """Call the model once and return the update."""
        context = read_run_context(config)
        cost_before = context.budget.estimated_cost
        write = get_stream_writer()
        update: dict[str, object] = {"approvals": {}, "replies": 1}

        try:
            response = await dependencies.model_client.call(
                dependencies.model_request(
                    state,
                    context,
                    messages=messages_for_model(state),
                    on_text=lambda text: write(TextPiece(text)),
                )
            )
        except ModelOutputTruncatedError:
            entry = harness_entry(CUT_OFF_NOTE.format(max_tokens=max_tokens))
        else:
            usage = response.usage
            update["context_tokens"] = usage.total_input_tokens + usage.output_tokens
            entry = (
                ChatEntry(
                    origin="model",
                    message=_with_unique_calls(response.message, state["entries"]),
                )
                if response.message["content"]
                else harness_entry(EMPTY_REPLY_NOTE)
            )

        cost = context.budget.estimated_cost - cost_before

        return {**update, "entries": [entry], "estimated_cost": state["estimated_cost"] + cost}

    return call_model


def _with_unique_calls(message: AssistantMessage, entries: Sequence[ChatEntry]) -> AssistantMessage:
    """Return the reply with a new identifier for every call whose own was used before."""
    used = {
        call.tool_call_identifier
        for entry in entries
        if entry["origin"] == "model"
        for call in tool_calls_in_message(entry["message"])
    }
    content: list[TextBlock | ToolCallBlock] = []

    for block in message["content"]:
        if block["type"] == "tool_call" and block["tool_call_identifier"] in used:
            new_identifier = ToolCallIdentifier(f"call_{uuid4().hex}")
            content.append(ToolCallBlock(**{**block, "tool_call_identifier": new_identifier}))
        else:
            content.append(block)

        if block["type"] == "tool_call":
            used.add(block["tool_call_identifier"])

    if content == message["content"]:
        return message

    # The provider's own copy has the old identifiers, so it must not be sent back.
    native_reply = NativeReply(provider_name="", content=[])

    return AssistantMessage(role="assistant", content=content, native_reply=native_reply)
