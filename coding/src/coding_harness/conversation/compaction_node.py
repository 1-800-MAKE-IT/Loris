"""The ``compact`` step: replaces what the model sees with one shorter message.

Contract
--------
``build_compaction_node(dependencies) -> async node(state, config) -> dict``. The step sends the
conversation once more, with ``dependencies.compaction_request`` at its end, and the same system
prompt and tools, so that the model's cache is used. The update:
- ``entries``: one ``summary`` entry, holding ``compacted_text``;
- ``context_start``: that entry, so the model sees nothing older. The older entries stay stored,
  for the history and for branches;
- ``context_tokens``: the message's estimated size;
- ``estimated_cost``: grown by what the calls cost.

Why everything is replaced: a model's reasoning is only valid in the exact conversation that
produced it, so keeping the last few replies would make them useless.

Errors, with the state unchanged: ``ModelResponseInvalidError`` when the model twice gives no
usable summary, that is no text, a tool call or a reply that was cut off; and every other failed
call. The user's messages being too long is found before the model is paid.

It reports nothing to the custom stream, so it also works outside a run, for ``/compact``.
This module does NOT decide when to shorten (``chat_graph.py``) or what the message holds.
"""

from collections.abc import Awaitable, Callable

from langchain_core.runnables import RunnableConfig

from base_harness.errors import ModelOutputTruncatedError, ModelResponseInvalidError
from base_harness.runtime import RunContext, read_run_context
from base_harness.types import text_of_message, tool_calls_in_message
from coding_harness.conversation.chat_dependencies import ChatDependencies
from coding_harness.conversation.chat_state import ChatState, harness_entry, summary_entry
from coding_harness.conversation.compacted_context import (
    compacted_text,
    require_room_for_user_messages,
)
from coding_harness.conversation.model_view import estimated_tokens, messages_for_model

_ATTEMPTS = 2


def build_compaction_node(
    dependencies: ChatDependencies,
) -> Callable[..., Awaitable[dict[str, object]]]:
    """Return the step that shortens the conversation."""

    async def compact(state: ChatState, config: RunnableConfig) -> dict[str, object]:
        """Replace the conversation with a summary."""
        require_room_for_user_messages(state["entries"])

        context = read_run_context(config)
        cost_before = context.budget.estimated_cost
        text = compacted_text(state["entries"], await _summary(state, context, dependencies))

        return {
            "entries": [summary_entry(text)],
            "context_start": len(state["entries"]),
            "context_tokens": estimated_tokens(text),
            "estimated_cost": (
                state["estimated_cost"] + context.budget.estimated_cost - cost_before
            ),
        }

    return compact


async def _summary(state: ChatState, context: RunContext, dependencies: ChatDependencies) -> str:
    """Ask the model for a summary, twice if needed."""
    request_entry = harness_entry(dependencies.compaction_request)
    asked = ChatState(**{**state, "entries": [*state["entries"], request_entry]})
    request = dependencies.model_request(state, context, messages=messages_for_model(asked))

    for _ in range(_ATTEMPTS):
        try:
            message = (await dependencies.model_client.call(request)).message
        except ModelOutputTruncatedError:
            continue

        text = text_of_message(message).strip()

        if text and not tool_calls_in_message(message):
            return text

    raise ModelResponseInvalidError(
        "The model gave no summary, so the conversation could not be shortened.",
        hint="Try again, or start a new chat.",
    )
