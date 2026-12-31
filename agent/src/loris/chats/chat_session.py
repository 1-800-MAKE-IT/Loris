"""``ChatSession``: one open chat, and everything that can be done with it.

Contract
--------
``ChatSession(record, *, storage, dependencies, system_prompt, limits, options)``. Hold
``storage.lock`` while using it. ``system_prompt`` is for a chat without messages; an older chat
keeps its own. ``limits`` are the caps of each turn (``turn_limits.py``).
- ``send(text)``: a new turn. ``continue_turn()``: goes on with one that was cut off.
  ``answer(decisions, *, allowed_commands=())``: goes on after ``ApprovalNeeded``, with decisions
  by ``question_identifier`` and commands to allow from now on. Each yields ``ChatUpdate``s.
- ``compact()``: shortens the conversation now. ``branch(number)``: stores a new chat with all
  before that turn, and returns its record. ``turns()`` and ``status()``: read the chat.
- ``rename(title)``. ``record``. ``options``: ``ChatOptions``, which may change at any time.

A turn may be cancelled, or fail, at any moment: what was finished is stored. The next call first
gives every interrupted tool call a result (``chat_thread.py``), so the chat is always usable.

Errors: ``ConfigurationError`` for an empty message, or an answer when nothing was asked. A failed
model call, a reached cap and any other library error propagate from the turn.

This module does NOT run steps (``conversation`` does) or build the dependencies.
"""

from collections.abc import AsyncIterator, Mapping, Sequence
from types import MappingProxyType
from typing import Any, cast

from langchain_core.runnables import RunnableConfig
from langgraph.types import Command

from base_harness.errors import ConfigurationError
from base_harness.runtime import read_run_context
from loris.chats.chat_history import Turn, turns_of
from loris.chats.chat_options import ChatOptions
from loris.chats.chat_record import ChatRecord, branch_of, title_from
from loris.chats.chat_storage import ChatStorage
from loris.chats.chat_thread import ChatThread
from loris.chats.chat_updates import (
    ApprovalNeeded,
    ChatPhase,
    ChatStatus,
    ChatUpdate,
    Compacted,
    TurnFinished,
)
from loris.chats.turn_limits import TurnLimits, new_turn_config
from loris.conversation import (
    ApprovalDecision,
    ChatDependencies,
    RunPermissions,
    build_chat_graph,
    build_compaction_node,
    new_chat_state,
    user_entry,
    with_permissions,
)


class ChatSession:
    """One open chat."""

    def __init__(
        self,
        record: ChatRecord,
        *,
        storage: ChatStorage,
        dependencies: ChatDependencies,
        system_prompt: str,
        limits: TurnLimits,
        options: ChatOptions,
    ) -> None:
        self.record = record
        self.options = options
        self._storage = storage
        self._limits = limits
        self._graph = build_chat_graph(dependencies, storage.checkpointer)
        self._thread = ChatThread(
            self._graph, record.chat_identifier, new_state=new_chat_state(system_prompt)
        )
        self._compact = build_compaction_node(dependencies)
        self._newly_allowed: list[str] = []
        self._start_turn()

    # ---- A turn ----

    async def send(self, text: str) -> AsyncIterator[ChatUpdate]:
        """Start a turn with the user's message."""
        if not text.strip():
            raise ConfigurationError("The message is empty.")

        state = await self._thread.repaired_state()
        graph_input: dict[str, object] = {"entries": [user_entry(text)]}

        if not state["entries"]:
            graph_input = {**state, **graph_input}
            title = self.record.title or title_from(text)
            self.record = self.record.model_copy(update={"title": title})

        await self._storage.save(self.record)
        self._start_turn()

        async for update in self._run(graph_input, self._config(state["allowed_commands"])):
            yield update

    async def continue_turn(self) -> AsyncIterator[ChatUpdate]:
        """Go on with a turn that was cut off."""
        state = await self._thread.repaired_state()
        self._start_turn()

        async for update in self._run({"entries": []}, self._config(state["allowed_commands"])):
            yield update

    async def answer(
        self, decisions: Mapping[str, ApprovalDecision], *, allowed_commands: Sequence[str] = ()
    ) -> AsyncIterator[ChatUpdate]:
        """Go on with a turn that waits for approval, under the same caps."""
        if (await self.status()).phase is not ChatPhase.AWAITING_APPROVAL:
            raise ConfigurationError("No call waits for approval.")

        # In the config too: the call may be a worker's, which has a state of its own, and this
        # chat's state takes the commands over only when the step around the worker is done.
        self._newly_allowed.extend(allowed_commands)
        config = self._config((await self._thread.state())["allowed_commands"], decisions)
        resume: Any = Command(resume=True, update={"allowed_commands": list(allowed_commands)})

        async for update in self._run(resume, config):
            yield update

    async def _run(self, graph_input: Any, config: RunnableConfig) -> AsyncIterator[ChatUpdate]:
        """Run the graph until the turn ends or needs the user."""
        async for kind, chunk in self._graph.astream(
            graph_input, config, stream_mode=["custom", "updates"], durability="sync"
        ):
            if kind == "custom":
                yield cast(ChatUpdate, chunk)
            elif "compact" in chunk:
                yield Compacted(cast(dict[str, Any], chunk)["compact"]["context_tokens"])

        status = await self.status()

        if status.phase is ChatPhase.AWAITING_APPROVAL:
            yield ApprovalNeeded(status.approval_requests)
        else:
            spent = read_run_context(config).budget
            yield TurnFinished(spent.estimated_cost, spent.model_call_count, status.context_tokens)

    # ---- Between turns ----

    async def compact(self) -> Compacted:
        """Shorten the conversation now, unless there is nothing to shorten."""
        state = await self._thread.repaired_state()

        if not state["entries"] or state["entries"][-1]["origin"] == "summary":
            return Compacted(state["context_tokens"])

        self._start_turn()
        update = await self._compact(state, self._config(state["allowed_commands"]))
        await self._thread.replace_context(update)

        return Compacted((await self._thread.state())["context_tokens"])

    async def branch(self, number: int) -> ChatRecord:
        """Store a new chat that holds everything before turn ``number``."""
        record = branch_of(self.record)
        await self._thread.copy_before_turn(number, record.chat_identifier)
        await self._storage.save(record)

        return record

    async def rename(self, title: str) -> None:
        """Give the chat a title of the user's own."""
        self.record = self.record.model_copy(update={"title": title_from(title)})

        if await self.turns():  # An empty chat is in no list yet.
            await self._storage.save(self.record)

    async def turns(self) -> tuple[Turn, ...]:
        """Return the chat's turns."""
        return turns_of((await self._thread.state())["entries"])

    async def status(self) -> ChatStatus:
        """Return where it stands."""
        return await self._thread.status()

    # ---- Config ----

    def _start_turn(self) -> None:
        """Give the next run caps that nothing has used yet."""
        self._turn_config = new_turn_config(self.record.chat_identifier, self._limits)

    def _config(
        self,
        allowed_commands: Sequence[str],
        decisions: Mapping[str, ApprovalDecision] = MappingProxyType({}),
    ) -> RunnableConfig:
        """Return this turn's config with what it may do now."""
        allowed = (*allowed_commands, *self._newly_allowed)
        mode, limit = self.options.approval_mode, self.options.compact_at_tokens

        return with_permissions(self._turn_config, RunPermissions(mode, limit, allowed, decisions))
