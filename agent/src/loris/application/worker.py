"""The worker: a subagent that does a piece of work, in a conversation of its own.

Contract
--------
- ``WORKER_NAME`` and ``WORKER_DESCRIPTION``: what the main agent and the gate are told it is.
- ``WorkerTool(dependencies, *, system_prompt)``: the ``delegate_to_worker`` tool, an
  ``AgentTool``. ``dependencies`` are the worker's own: its tools, its reviewer and its
  ``maximum_replies``. ``system_prompt`` is an async function without arguments.
- ``invoke(arguments, config)``:
  1. arguments that are no ``SubagentBrief`` go back as feedback, without a model call;
  2. the brief starts the same graph that runs a chat, inside the step of the call. So approvals,
     interruption, saving and shortening work as they do for the main agent;
  3. its last reply is the outcome, cut after ``_REPORT_CHARACTERS``;
  4. a worker that used all its replies without a report gives an error that names the files it
     worked on.

Approvals: the worker's question stops the whole turn. When the user has answered, the step of the
call runs again, and LangGraph takes the worker up where it stopped: nothing is done twice.

Errors: every exception of the graph ends the turn, as for the main agent.

This module does NOT decide what the worker may do (``conversation/permissions.py`` does) or how
its work is judged (``subagent_gate.py``).
"""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Final

from langchain_core.runnables import RunnableConfig

from base_harness.runtime import child_runnable_config
from base_harness.tools import ToolOutcome, tool_description_for, validate_tool_arguments
from base_harness.types import (
    AgentName,
    ToolDescription,
    ToolName,
    text_of_message,
    tool_calls_in_message,
)
from loris.application.subagent_brief import SubagentBrief
from loris.conversation import (
    ChatDependencies,
    ChatEntry,
    build_chat_graph,
    is_turn_over,
    new_chat_state,
    user_entry,
)

WORKER_NAME: Final = "worker"
WORKER_DESCRIPTION: Final = (
    "it does one piece of work with commands and changes to files, checks it, and reports what it "
    "did. It works under the same approval mode as you."
)

_TOOL_NAME: Final = ToolName(f"delegate_to_{WORKER_NAME}")
_REPORT_CHARACTERS: Final = 4_000

# Every step counts for LangGraph; the replies and the turn's budget are the real limits.
_RECURSION_LIMIT: Final = 10_000


class WorkerTool:
    """The tool that hands a piece of work to a worker."""

    def __init__(
        self, dependencies: ChatDependencies, *, system_prompt: Callable[[], Awaitable[str]]
    ) -> None:
        self._maximum_replies = dependencies.maximum_replies
        self._graph = build_chat_graph(dependencies, None)
        self._system_prompt = system_prompt

    @property
    def name(self) -> ToolName:
        """The tool's name."""
        return _TOOL_NAME

    @property
    def tool_description(self) -> ToolDescription:
        """What the main agent is told about the tool."""
        return tool_description_for(
            _TOOL_NAME,
            f"Delegate a task to the {WORKER_NAME} subagent: {WORKER_DESCRIPTION}",
            SubagentBrief,
        )

    async def invoke(
        self, arguments: Mapping[str, object] | str, config: RunnableConfig
    ) -> ToolOutcome:
        """Have the work done and return the report."""
        # ---- 1. The brief ----
        brief = validate_tool_arguments(arguments, SubagentBrief)

        if isinstance(brief, str):
            return ToolOutcome(brief, is_error=True)

        # ---- 2. The work; when it goes on after a question, LangGraph ignores this input ----
        state = new_chat_state(await self._system_prompt())
        end = await self._graph.ainvoke(
            {**state, "entries": [user_entry(brief.task_text())]},
            child_runnable_config(
                config, agent_name=AgentName(WORKER_NAME), recursion_limit=_RECURSION_LIMIT
            ),
        )
        entries: Sequence[ChatEntry] = end["entries"]

        # ---- 3. The report ----
        if is_turn_over(entries):
            return ToolOutcome(_cut(text_of_message(entries[-1]["message"])), is_error=False)

        # ---- 4. No report ----
        return ToolOutcome(
            f"The worker stopped unfinished after {self._maximum_replies} replies. "
            f"{_changed_files(entries)} Check what is there, then give it a smaller task.",
            is_error=True,
        )


def _cut(report: str) -> str:
    """Return the report, shortened when it is too long for the main conversation."""
    if len(report) <= _REPORT_CHARACTERS:
        return report

    return f"{report[:_REPORT_CHARACTERS]}\n[The rest of the report was cut.]"


def _changed_files(entries: Sequence[ChatEntry]) -> str:
    """Return a sentence about the files the worker tried to change with its file tools."""
    paths = {
        str(call.arguments["path"])
        for entry in entries
        for call in tool_calls_in_message(entry["message"])
        if call.tool_name in ("edit_file", "write_file")
        and not isinstance(call.arguments, str)
        and "path" in call.arguments
    }

    if not paths:
        return "It used no file tool to change anything, but its commands may have."

    return f"It worked on {', '.join(sorted(paths))}, and its commands may have changed more."
