"""What the library must know about each model a provider serves, and the one cost formula.

Contract
--------
Public names:
- ``ModelPrice(HarnessSettings)``: USD per million tokens. All required, floats ``>= 0``:
  ``input_per_million``, ``output_per_million``, ``cache_read_per_million`` and
  ``cache_write_per_million``. ``cost_of(usage: TokenUsage) -> float`` is **the one cost
  formula**: each count times its own price, divided by one million.
- ``ModelEntry(HarnessSettings)``: one model at one provider.
  - ``model_identifier``: the neutral id that agent settings use;
  - ``wire_name``: the provider's own name for the model, sent in requests;
  - ``reasoning: bool``: whether requests ask the model to reason;
  - ``effort_levels``: the effort levels the model accepts; may be empty;
  - ``price: ModelPrice | None`` (default ``None``: unpriced; a run with a cost cap
    refuses such a model).
- ``ModelTable(entries)``: an immutable lookup by neutral id.
  - ``entry_for(model, effort) -> ModelEntry`` raises ``ConfigurationError`` when the model
    is not listed, or when ``effort`` is not ``None`` and the model does not accept it.

Invariants:
- Model ids are unique: ``provider_settings.py`` rejects a repeated one.
- An unpriced model stays unpriced: nothing here guesses a price.
- One price per model, whatever the prompt length. Claude Haiku 5.5 costs five times more
  for a prompt over 100,000 tokens, so its cost is underestimated there.

This module does NOT enforce budgets (``runtime.RunBudgetLedger`` does) and holds no model
data: the entries come from a provider config file.
"""

from collections.abc import Sequence

from pydantic import Field

from base_harness.config import HarnessSettings
from base_harness.errors import ConfigurationError
from base_harness.types import EffortLevel, ModelIdentifierField, TokenUsage

TOKENS_PER_MILLION = 1_000_000


# ---- One model ----


class ModelPrice(HarnessSettings):
    """The price of one model at one provider, in USD per million tokens."""

    input_per_million: float = Field(ge=0, description="USD per million uncached input tokens.")
    output_per_million: float = Field(ge=0, description="USD per million output tokens.")
    cache_read_per_million: float = Field(
        ge=0, description="USD per million tokens read from the prompt cache."
    )
    cache_write_per_million: float = Field(
        ge=0,
        description="USD per million tokens written to the prompt cache, at its lifetime.",
    )

    def cost_of(self, usage: TokenUsage) -> float:
        """Return the USD cost of ``usage`` at this price (the one cost formula)."""
        weighted_tokens = (
            usage.input_tokens * self.input_per_million
            + usage.output_tokens * self.output_per_million
            + usage.cache_read_input_tokens * self.cache_read_per_million
            + usage.cache_write_input_tokens * self.cache_write_per_million
        )

        return weighted_tokens / TOKENS_PER_MILLION


class ModelEntry(HarnessSettings):
    """One model at one provider: its names, abilities and price."""

    model_identifier: ModelIdentifierField = Field(
        description="The neutral model id agent settings use, for example claude-opus-5-5."
    )
    wire_name: str = Field(
        min_length=1, description="The provider's own name for the model, sent in requests."
    )
    reasoning: bool = Field(description="Whether requests ask the model to reason.")
    effort_levels: tuple[EffortLevel, ...] = Field(
        description="The effort levels the model accepts; empty when it takes none."
    )
    price: ModelPrice | None = Field(default=None, description="The price; None: unpriced.")


# ---- The provider's models ----


class ModelTable:
    """The models of one provider, by neutral id."""

    def __init__(self, entries: Sequence[ModelEntry]) -> None:
        self._entries = {entry.model_identifier: entry for entry in entries}

    def entry_for(self, model: str, effort: EffortLevel | None) -> ModelEntry:
        """Return the entry of ``model``, once it is known to accept ``effort``."""
        entry = self._entries.get(model)

        if entry is None:
            raise ConfigurationError(
                f"The provider config does not list the model '{model}'.",
                hint="Add the model to `provider.models`, or use one that is listed.",
                details={"listed_models": ", ".join(sorted(self._entries))},
            )

        if effort is not None and effort not in entry.effort_levels:
            raise ConfigurationError(
                f"The model '{model}' does not accept the effort level '{effort}'.",
                hint="Use an accepted level, or leave `effort` out for the model's default.",
                details={"accepted_levels": ", ".join(entry.effort_levels)},
            )

        return entry
