"""``ChatThread``: the stored state of one chat, read and changed between turns.

Contract
--------
``ChatThread(graph, chat_identifier, *, new_state)``:
- ``state()``: the stored state, or ``new_state`` when nothing was said yet;
- ``repaired_state()``: the same, once every interrupted tool call has a result. This also
  withdraws a question that waits for approval: its call gets a result and never runs.
  A step that was stopped while it was being saved has its result stored, but not yet as part of
  the state. ``state()`` shows it and a later change would lose or misplace it, so the repair
  first makes it part of the state;
- ``status() -> ChatStatus``;
- ``replace_context(update)``: stores what the ``compact`` step returned;
- ``copy_before_turn(number, chat_identifier)``: stores a branch under a new identifier.

Every change is made as if a step of the graph had made it, so the graph can go on from it. None
leaves a tool call without a result, so no approval mode is needed here.

This module does NOT run the graph (``chat_session.py`` does).
"""

from collections.abc import Mapping
from typing import Any, cast

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END
from langgraph.types import StateSnapshot

from loris.chats.chat_history import results_for_interrupted_calls, state_before_turn
from loris.chats.chat_updates import ChatPhase, ChatStatus
from loris.conversation import (
    ApprovalRequest,
    ChatGraph,
    ChatState,
    RunPermissions,
    is_turn_over,
    with_permissions,
)
from loris.conversation.chat_graph import REQUEST_APPROVAL, RUN_TOOL
from loris.conversation.model_view import context_size


class ChatThread:
    """The stored state of one chat."""

    def __init__(self, graph: ChatGraph, chat_identifier: str, *, new_state: ChatState) -> None:
        self._graph = graph
        self._config = _thread_config(chat_identifier)
        self._new_state = new_state

    # ---- Reading ----

    async def state(self) -> ChatState:
        """Return the stored state, or that of a new chat."""
        values = (await self._graph.aget_state(self._config)).values

        return cast(ChatState, values) if values.get("entries") else self._new_state

    async def status(self) -> ChatStatus:
        """Return where the chat stands."""
        state = await self.state()
        snapshot = await self._graph.aget_state(self._config)
        requests = await self._open_questions(snapshot)

        if requests:
            phase = ChatPhase.AWAITING_APPROVAL
        else:
            phase = ChatPhase.READY if is_turn_over(state["entries"]) else ChatPhase.CUT_OFF

        return ChatStatus(phase, requests, context_size(state), state["estimated_cost"])

    async def _open_questions(self, snapshot: StateSnapshot) -> tuple[ApprovalRequest, ...]:
        """Return what the user is asked now.

        A question of a worker stays on the step of the main graph around it until the worker is
        done, also when it was answered. So only the worker's own graph knows if it still waits.
        """
        questions: list[ApprovalRequest] = []

        for task in snapshot.tasks:
            interrupts = task.interrupts

            if interrupts and task.name == RUN_TOOL:
                inside = {**self._config["configurable"], "checkpoint_ns": f"{task.name}:{task.id}"}
                interrupts = (await self._graph.aget_state({"configurable": inside})).interrupts

            questions.extend(request for item in interrupts for request in item.value)

        return tuple(questions)

    # ---- Changing ----

    async def repaired_state(self) -> ChatState:
        """Return the state once every interrupted call has a result."""
        snapshot = await self._graph.aget_state(self._config)

        # Not `next`: it leaves out a step that finished and was not saved.
        if snapshot.tasks:
            # LangGraph's way to save the steps that finished and drop the ones that did not.
            await self._graph.aupdate_state(self._config, None, as_node=END)

        # A question of the main agent itself is asked before the call runs; a worker's is not.
        was_asking = any(task.name == REQUEST_APPROVAL for task in snapshot.tasks)
        results = results_for_interrupted_calls(await self.state(), had_started=not was_asking)

        if results:
            await self._graph.aupdate_state(self._config, {"entries": results}, as_node="run_tool")

        return await self.state()

    async def replace_context(self, update: Mapping[str, object]) -> None:
        """Store the result of a compaction."""
        await self._graph.aupdate_state(self._config, dict(update), as_node="compact")

    async def copy_before_turn(self, number: int, chat_identifier: str) -> None:
        """Store everything before turn ``number`` as the chat ``chat_identifier``."""
        state = state_before_turn(await self.state(), number)

        await self._graph.aupdate_state(
            _thread_config(chat_identifier), cast(dict[str, Any], state), as_node="call_model"
        )


def _thread_config(chat_identifier: str) -> RunnableConfig:
    """Return the config that reads and changes the stored state of a chat.

    LangGraph also asks for the next step after such a change, and that rule reads the permissions.
    Nothing runs then, so they allow nothing.
    """
    config: RunnableConfig = {"configurable": {"thread_id": chat_identifier}}

    return with_permissions(config, RunPermissions("plan", compact_at_tokens=None))
