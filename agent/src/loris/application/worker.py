"""The worker: a subagent that does a piece of work, in a conversation of its own.

Contract
--------
- ``WORKER_NAME`` and ``WORKER_DESCRIPTION``: what the main agent and the gate are told it is.
- ``WorkerTool(dependencies, *, reviewer, maximum_replies, system_prompt)``: the
  ``delegate_to_worker`` tool, an ``AgentTool``. ``dependencies`` are what the worker works with.
  There is no worker without a ``reviewer``. ``system_prompt`` is an async function without
  arguments.
- ``invoke(arguments, config)``:
  1. arguments that are no ``SubagentBrief`` go back as feedback, without a model call;
  2. the brief starts the same graph that runs a chat, inside the step of the call. So approvals,
     interruption, saving and shortening work as they do for the main agent;
  3. its last reply is the outcome, cut after ``_REPORT_CHARACTERS``. It says so when the gate
     gave no usable verdict on it;
  4. a worker that used all its replies without a report gives an error. It names the files it
     changed, and holds its last words and what the gate missed, if there are any.

Approvals: the worker's question stops the whole turn. When the user has answered, the step of the
call runs again, and LangGraph takes the worker up where it stopped: nothing is done twice.

Errors: every exception of the graph ends the turn, as for the main agent.

This module does NOT decide what the worker may do (``conversation/permissions.py`` does) or how
its work is judged (``subagent_gate.py``).
"""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import replace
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
    Review,
    Reviewer,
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
_UNCHECKED: Final = "[Nobody checked this: the reviewer gave no usable verdict. Check it yourself.]"

# Every step counts for LangGraph; the replies and the turn's budget are the real limits.
_RECURSION_LIMIT: Final = 10_000


class WorkerTool:
    """The tool that hands a piece of work to a worker."""

    def __init__(
        self,
        dependencies: ChatDependencies,
        *,
        reviewer: Reviewer,
        maximum_replies: int,
        system_prompt: Callable[[], Awaitable[str]],
    ) -> None:
        own = replace(dependencies, reviewer=reviewer, maximum_replies=maximum_replies)
        self._maximum_replies = maximum_replies
        self._graph = build_chat_graph(own, None)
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
            is_checked = end["review"]["outcome"] != "no_verdict"
            report = _cut(text_of_message(entries[-1]["message"]))

            return ToolOutcome(report if is_checked else f"{report}\n{_UNCHECKED}", is_error=False)

        # ---- 4. No report ----
        return ToolOutcome(
            f"The worker stopped unfinished after {self._maximum_replies} replies. "
            f"{_changed_files(entries)}{_last_words(entries, end['review'])}\n"
            "Check what is there, then give it a smaller task.",
            is_error=True,
        )


def _cut(report: str) -> str:
    """Return the report, shortened when it is too long for the main conversation."""
    if len(report) <= _REPORT_CHARACTERS:
        return report

    return f"{report[:_REPORT_CHARACTERS]}\n[The rest of the report was cut.]"


def _changed_files(entries: Sequence[ChatEntry]) -> str:
    """Return a sentence about the files that the worker's file tools changed."""
    succeeded = {
        block["tool_call_identifier"]
        for entry in entries
        for block in entry["message"]["content"]
        if block["type"] == "tool_result" and not block["is_error"]
    }
    paths = {
        str(call.arguments["path"])
        for entry in entries
        for call in tool_calls_in_message(entry["message"])
        if call.tool_name in ("edit_file", "write_file")
        and not isinstance(call.arguments, str)
        and call.tool_call_identifier in succeeded
    }

    if not paths:
        return "It changed nothing with its file tools, but its commands may have."

    return f"It changed {', '.join(sorted(paths))}, and its commands may have changed more."


def _last_words(entries: Sequence[ChatEntry], review: Review | None) -> str:
    """Return what the worker said last, and why the gate sent its work back."""
    texts = [text_of_message(entry["message"]) for entry in entries if entry["origin"] == "model"]
    said = next((text for text in reversed(texts) if text.strip()), "")
    words = f"\nIts last words: {_cut(said)}" if said else ""

    return f"{words}\nIts reviewer said: {review['feedback']}" if review else words
