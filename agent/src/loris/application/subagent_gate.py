"""The gate that every subagent has: one model call that checks if its work is sufficient.

Contract
--------
- ``gate_settings(model) -> GateSettings``: the gate as the library's ``GatedReactAgent`` wants it.
- ``subagent_reviewer(model, *, name, description, model_client, prompts, events) -> Reviewer``: the
  same gate for a subagent that runs as a chat graph (``conversation/review_node.py``).

Both use the prompts ``subagent_gate_system`` and ``gate_review``. The rule is in the first: reject
only what is clearly unfinished, against the task, or claimed without support, and never ask for
more than the task did. A pedantic gate would cost more work than it saves.

The reviewer sees the last ``_TRANSCRIPT_CHARACTERS`` of the work. That is about 15,000 tokens, so
it fits beside a reply in the 65,536 tokens of the local server.

This module does NOT say what happens to rejected work: it goes back once, with the feedback.
"""

from functools import partial
from typing import Final

from base_harness.agents import GateSettings
from base_harness.agents.gate import Gate
from base_harness.agents.gate_call import ask_verifier
from base_harness.models import ModelClient, ModelSettings
from base_harness.observability import EventDispatcher
from base_harness.prompts import PromptLibrary
from base_harness.types import PromptName
from loris.conversation import Reviewer

_TRANSCRIPT_CHARACTERS: Final = 60_000


def gate_settings(model: ModelSettings) -> GateSettings:
    """Return the settings of the gate."""
    return GateSettings(
        model=model,
        system_prompt=PromptName("subagent_gate_system"),
        review_prompt=PromptName("gate_review"),
        transcript_max_characters=_TRANSCRIPT_CHARACTERS,
    )


def subagent_reviewer(
    model: ModelSettings,
    *,
    name: str,
    description: str,
    model_client: ModelClient,
    prompts: PromptLibrary,
    events: EventDispatcher,
) -> Reviewer:
    """Return the gate of the subagent ``name``."""
    settings = gate_settings(model)
    system_prompt = prompts.render(
        settings.system_prompt, {"agent_name": name, "description": description}
    )

    return partial(
        ask_verifier,
        Gate(settings, system_prompt),
        model_client=model_client,
        prompts=prompts,
        events=events,
    )
