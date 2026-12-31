"""``ask_verifier``: the one model call that judges a piece of finished work.

Contract
--------
Public name:
- ``async ask_verifier(gate, *, task, messages, candidate_output, context, model_client,
  prompts, events) -> VerifierAnswer``: renders ``gate.settings.review_prompt`` with ``task``,
  ``transcript``
  (``render_transcript`` of ``messages``, cut to ``transcript_max_characters``) and
  ``candidate_output_json`` (sorted, indented JSON, non-ASCII text kept), and sends it as one
  user message, with no tools and ``output_schema=GateVerdict.model_json_schema()``. The gate's
  own model settings apply; run overrides do not. It emits ``GateVerdictIssued``.
- ``VerifierAnswer``: a frozen, slotted dataclass ``{verdict: GateVerdict, usage: TokenUsage}``.

A server that does not enforce the schema may put the verdict in a Markdown code fence, so one
fence around the whole reply is taken off. A reply that still is not a verdict is asked for once
more, as is one that was cut off. After that ``AgentReviewFailedError`` is raised: a gate never
fails open.

``GatedReactAgent`` uses it through its gate node, and so may any other graph with a gate.

This module does NOT decide what happens to rejected work (its callers do).
"""

import json
import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from pydantic import ValidationError

from base_harness.agents.gate import Gate, GateVerdict
from base_harness.agents.loop_parts import scope_of
from base_harness.agents.transcript import render_transcript
from base_harness.errors import AgentReviewFailedError, ModelOutputTruncatedError
from base_harness.models import ModelClient, ModelRequest
from base_harness.observability import EventDispatcher, GateVerdictIssued
from base_harness.prompts import PromptLibrary
from base_harness.runtime import RunContext
from base_harness.types import (
    ConversationMessage,
    TokenUsage,
    text_of_message,
    user_text_message,
)

_ATTEMPTS: Final = 2
_CODE_FENCE: Final = re.compile(r"\A\s*```(?:json)?\s*\n(.*)\n\s*```\s*\Z", re.DOTALL)


@dataclass(frozen=True, slots=True)
class VerifierAnswer:
    """The verdict, and what it took to get it."""

    verdict: GateVerdict
    usage: TokenUsage


async def ask_verifier(
    gate: Gate,
    *,
    task: str,
    messages: Sequence[ConversationMessage],
    candidate_output: Mapping[str, object] | None,
    context: RunContext,
    model_client: ModelClient,
    prompts: PromptLibrary,
    events: EventDispatcher,
) -> VerifierAnswer:
    """Return the verifier's verdict on ``candidate_output``."""
    # ---- 1. The review message ----
    review = prompts.render(
        gate.settings.review_prompt,
        {
            "task": task,
            "transcript": render_transcript(
                messages, max_characters=gate.settings.transcript_max_characters
            ),
            "candidate_output_json": json.dumps(
                candidate_output, indent=2, sort_keys=True, ensure_ascii=False
            ),
        },
    )
    request = ModelRequest(
        scope_of(context),
        gate.settings.model,
        gate.system_prompt.text,
        (user_text_message(review.text),),
        (),
        context.budget,
        output_schema=GateVerdict.model_json_schema(),
    )

    # ---- 2. The call, and one more when the reply is no verdict ----
    usage = TokenUsage()

    for attempt in range(1, _ATTEMPTS + 1):
        try:
            response = await model_client.call(request)
            usage += response.usage
            verdict = _verdict_in(text_of_message(response.message))
        except (ValidationError, ModelOutputTruncatedError) as error:
            if attempt == _ATTEMPTS:
                raise AgentReviewFailedError("The reviewer gave no usable verdict.") from error
        else:
            break

    # ---- 3. The event ----
    events.emit(
        GateVerdictIssued(
            scope=scope_of(context),
            occurred_at=time.time(),
            approved=verdict.approved,
            feedback_preview=events.preview(verdict.feedback),
        )
    )

    return VerifierAnswer(verdict, usage)


def _verdict_in(text: str) -> GateVerdict:
    """Return the verdict that ``text`` holds, with or without a code fence around it."""
    fenced = _CODE_FENCE.match(text)

    return GateVerdict.model_validate_json(fenced.group(1) if fenced else text, strict=True)
