"""Model settings: which model one agent calls, how long it may answer and how hard it works.

Contract
--------
Public name:
- ``ModelSettings(HarnessSettings)`` (strict, frozen, unknown keys rejected): one agent's
  choices.
  - ``model_identifier`` (required, ``ModelIdentifierField``): the neutral model id, for
    example ``claude-opus-5-5``; it must be an entry of the provider's ``models``.
  - ``max_tokens: int`` (default ``16000``, at least 1): the output token cap per call.
  - ``effort: EffortLevel | None`` (default ``None``): ``None`` sends no effort, so the
    model uses its own default effort.

Inputs and outputs: built from YAML through ``base_harness.config`` (or in code with
exact types); read by ``ModelClient``.

Errors: invalid data fails Pydantic validation (raw ``ValidationError``).

Invariants: each default is written once, here, on its field.

This module does NOT hold facts about a model (its price, wire name, reasoning and accepted
effort levels are in the provider's model table) or about caching (the provider's settings).
"""

from pydantic import Field

from base_harness.config import HarnessSettings
from base_harness.types import EffortLevel, ModelIdentifierField


class ModelSettings(HarnessSettings):
    """The model one agent calls, its output cap and its effort."""

    model_identifier: ModelIdentifierField = Field(
        description="Neutral model id, listed in the provider's models, e.g. claude-opus-5-5."
    )
    max_tokens: int = Field(default=16000, ge=1, description="Output token cap per call.")
    effort: EffortLevel | None = Field(
        default=None, description="None: the model's own default effort."
    )
