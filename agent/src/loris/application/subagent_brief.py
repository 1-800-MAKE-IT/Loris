"""``SubagentBrief``: what the main agent must say to hand a piece of work to a subagent.

Contract
--------
``SubagentBrief(DelegateArguments)``: the arguments of every ``delegate_to_...`` tool, all
required and none empty:
- ``task``: one narrow result;
- ``context``: why it matters, and everything already known that the subagent needs;
- ``done_when``: the end, and what to report.

``task_text() -> str``: all three under headings, the first and only message a subagent gets. Its
reviewer judges the work by the same text.

Why three fields and not one: a subagent sees nothing of the conversation, and wanders without an
end. A brief that leaves one out is sent back before it costs a model call.

This module does NOT start a subagent (``explorer.py`` and ``worker.py`` do).
"""

from pydantic import Field

from base_harness.agents.delegation_tool import DelegateArguments


class SubagentBrief(DelegateArguments):
    """One piece of work for a subagent."""

    task: str = Field(min_length=1, description="One narrow task that it can finish.")
    context: str = Field(
        min_length=1,
        description=(
            "It sees nothing of this conversation, so tell it all it needs: why the task matters, "
            "what you know already, decisions and limits, and exact paths and names."
        ),
    )
    done_when: str = Field(
        min_length=1, description="When it is finished, how to check that, and what to report."
    )

    def task_text(self) -> str:
        """Return the brief as the subagent's first message."""
        return (
            f"# Task\n\n{self.task}\n\n"
            f"# Context\n\n{self.context}\n\n"
            f"# Done when\n\n{self.done_when}"
        )
