"""One task, one answer: the coding harness without a conversation.

Contract
--------
- ``OneShotResult``: ``{chat_identifier, reply, estimated_cost, model_calls, context_tokens}``: a
  Pydantic model, so that it can be printed as JSON.
- ``async run_once(session, task, *, report) -> OneShotResult``: sends ``task`` and follows the
  turn to its end. ``report`` gets a line for each tool call that starts and each one that
  fails. The second names its call, because a refused call never started.
  - Nobody is there to approve anything, so a call that needs approval is refused, and the model
    is told why and goes on without it. ``--mode auto`` is for work that needs such calls.

Errors of the turn propagate. The chat is stored either way, and ``chat`` can open it.

This module does NOT print (``cli.py`` does).
"""

from collections.abc import AsyncIterator, Callable
from typing import Final

from base_harness.config import HarnessDataModel
from base_harness.types import text_of_message
from coding_harness.chats import ApprovalNeeded, ChatSession, ChatUpdate, TurnFinished
from coding_harness.conversation import ApprovalDecision, ToolFinished, ToolStarted
from coding_harness.terminal.tool_text import printable, tool_call_line

_REFUSAL: Final = ApprovalDecision(
    approved=False, feedback="Nobody can approve calls in this run. Do what you can without it."
)


class OneShotResult(HarnessDataModel):
    """The answer to one task, and what it took."""

    chat_identifier: str
    reply: str
    estimated_cost: float
    model_calls: int
    context_tokens: int


async def run_once(
    session: ChatSession, task: str, *, report: Callable[[str], None]
) -> OneShotResult:
    """Do ``task`` and return the answer."""
    last = await _follow(session.send(task), report)

    while isinstance(last, ApprovalNeeded):
        refusals = {request["tool_call_identifier"]: _REFUSAL for request in last.requests}
        last = await _follow(session.answer(refusals), report)

    assert isinstance(last, TurnFinished)  # A turn has no other last update.
    turns = await session.turns()

    return OneShotResult(
        chat_identifier=session.record.chat_identifier,
        reply=text_of_message(turns[-1].entries[-1]["message"]),
        estimated_cost=last.estimated_cost,
        model_calls=last.model_calls,
        context_tokens=last.context_tokens,
    )


async def _follow(
    updates: AsyncIterator[ChatUpdate], report: Callable[[str], None]
) -> ChatUpdate | None:
    """Report the updates and return the last one."""
    last: ChatUpdate | None = None

    async for last in updates:
        if isinstance(last, ToolStarted):
            report(tool_call_line(last.call))
        elif isinstance(last, ToolFinished) and last.is_error:
            reason = printable(last.content.splitlines()[0])
            report(f"  failed: {tool_call_line(last.call)}: {reason}")

    return last
