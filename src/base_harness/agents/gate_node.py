"""The ``gate`` node: has the candidate output of a gated agent judged, once.

Contract
--------
Public name:
- ``build_gate_node(parts) -> async node(state, config) -> dict`` does these steps in
  order (``parts.gate`` is set: the graph has this node only for a gated agent):
  1. ``emit_call`` is the single ``emit_output`` call of the last message;
  2. ``ask_verifier`` judges ``state["candidate_output"]`` against the text of the first
     message, which is the task, and the whole conversation;
  3. the update always holds the summed ``usage``, ``"candidate_output": None`` and
     ``"gate_has_run": True``; the gate call does not count towards ``max_model_calls``;
  4. approved: it adds ``"output": state["candidate_output"]``;
  5. it answers the emit call in one user message: ``ACCEPTED_TEXT`` when approved, else
     the reviewer's feedback with ``is_error=True``, so the model revises and emits again.

Errors: those of ``ask_verifier`` end the run.

This module does NOT call the model itself (``gate_call.py`` does), route
(``graph_builder.py``) or validate the agent's own output.
"""

from collections.abc import Awaitable, Callable
from typing import cast

from langchain_core.runnables import RunnableConfig

from base_harness.agents.agent_state import AgentState
from base_harness.agents.gate import Gate
from base_harness.agents.gate_call import ask_verifier
from base_harness.agents.loop_parts import LoopParts
from base_harness.agents.tools_node import ACCEPTED_TEXT
from base_harness.runtime import read_run_context
from base_harness.types import (
    TokenUsage,
    text_of_message,
    tool_calls_in_message,
    tool_result_block,
    user_tool_results_message,
)

# ---- Node ----


def build_gate_node(
    parts: LoopParts,
) -> Callable[..., Awaitable[dict[str, object]]]:
    """Return the ``gate`` node of the gated agent described by ``parts``."""
    # The graph builder adds this node only when the agent has a gate.
    gate = cast(Gate, parts.gate)

    async def run_gate(state: AgentState, config: RunnableConfig) -> dict[str, object]:
        # ---- 1. The emit call under review ----
        [emit_call] = tool_calls_in_message(state["messages"][-1])

        # ---- 2. The verdict ----
        answer = await ask_verifier(
            gate,
            task=text_of_message(state["messages"][0]),
            messages=state["messages"],
            candidate_output=state["candidate_output"],
            context=read_run_context(config),
            model_client=parts.dependencies.model_client,
            prompts=parts.dependencies.prompts,
            events=parts.dependencies.events,
        )

        # ---- 3. Always: usage, the candidate cleared, the gate marked as run ----
        usage = TokenUsage.from_dict(state["usage"]) + answer.usage
        update: dict[str, object] = {
            "usage": usage.to_dict(),
            "candidate_output": None,
            "gate_has_run": True,
        }

        # ---- 4. Approved: the candidate is the output; rejected: the feedback goes back ----
        if answer.verdict.approved:
            result_text = ACCEPTED_TEXT
            update["output"] = state["candidate_output"]
        else:
            result_text = (
                f"A reviewer rejected this output. Feedback: {answer.verdict.feedback}\n"
                "Revise your work and call emit_output again."
            )

        # ---- 5. The emit call is answered either way ----
        result_block = tool_result_block(
            emit_call.tool_call_identifier, result_text, is_error=not answer.verdict.approved
        )
        update["messages"] = [user_tool_results_message([result_block])]

        return update

    return run_gate
