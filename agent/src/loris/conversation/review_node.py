"""The ``review`` step: one model call that checks a subagent's finished work.

Contract
--------
- ``Reviewer``: how the step asks for a verdict. The library's ``ask_verifier`` with its gate and
  collaborators filled in is one.
- ``build_review_node(reviewer) -> async node(state, config) -> dict``. The graph comes here when
  the work of a subagent is over and was not reviewed yet.
  - The reviewer gets the first entry, which is the task, the whole conversation, and the last
    reply as the output.
  - The update holds the ``review``. Approved: the graph ends.
  - Rejected: it also adds the feedback as an entry of the harness, so the model goes on.
  - No usable verdict: the graph ends too. Finished work is not lost to a bad reviewer, and the
    ``review`` says that nobody checked it.
  - Either way it happens once: the work after a rejection is not reviewed again. What it cost
    is added to ``estimated_cost``.

Why a step of the graph and not a wrapper around it: a step is saved. A subagent that stopped for
an approval goes on later without a second review of the same work.

The main agent has no reviewer: the user judges its work.

This module does NOT decide what is good enough (the gate's prompt does).
"""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from typing import Any, Protocol

from langchain_core.runnables import RunnableConfig

from base_harness.agents.gate_call import VerifierAnswer
from base_harness.errors import AgentReviewFailedError
from base_harness.runtime import RunContext, read_run_context
from base_harness.types import ConversationMessage, text_of_message
from loris.conversation.chat_state import ChatState, Review, harness_entry


class Reviewer(Protocol):
    """Judges a finished piece of work."""

    async def __call__(
        self,
        *,
        task: str,
        messages: Sequence[ConversationMessage],
        candidate_output: Mapping[str, object] | None,
        context: RunContext,
    ) -> VerifierAnswer:
        """Return the verdict on ``candidate_output``."""
        ...


def build_review_node(reviewer: Reviewer) -> Callable[..., Awaitable[dict[str, object]]]:
    """Return the step that has a subagent's work checked."""

    async def review_work(state: ChatState, config: RunnableConfig) -> dict[str, object]:
        """Have the work judged; send it back if it is not sufficient."""
        messages = [entry["message"] for entry in state["entries"]]
        context = read_run_context(config)
        cost_before = context.budget.estimated_cost

        try:
            answer = await reviewer(
                task=text_of_message(messages[0]),
                messages=messages,
                candidate_output={"report": text_of_message(messages[-1])},
                context=context,
            )
        except AgentReviewFailedError:
            review = Review(outcome="no_verdict", feedback="")
        else:
            verdict = answer.verdict
            outcome: Any = "approved" if verdict.approved else "rejected"
            review = Review(outcome=outcome, feedback=verdict.feedback)

        cost = context.budget.estimated_cost - cost_before
        is_rejected = review["outcome"] == "rejected"

        return {
            "review": review,
            "estimated_cost": state["estimated_cost"] + cost,
            "entries": [harness_entry(_rejection(review["feedback"]))] if is_rejected else [],
        }

    return review_work


def _rejection(feedback: str) -> str:
    """Return what the model is told about work that was not sufficient."""
    return (
        f"A reviewer checked your work and did not accept it: {feedback}\n"
        "Put that right, then write your whole report again."
    )
