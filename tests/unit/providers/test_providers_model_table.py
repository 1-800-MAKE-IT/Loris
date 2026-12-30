"""Unit tests for the model table: the one cost formula, and which models may be used.

Contract under test (``providers/model_table.py``):
- ``ModelPrice.cost_of``: each of the four counts times its own price, per million tokens;
- ``ModelTable.entry_for`` finds a model by its neutral id, and raises ``ConfigurationError``
  for one that is not listed or an effort level it does not accept. No effort is always
  accepted: the model then uses its own default.
Which models exist is configuration, so the entry here is an example, not a real price list.
"""

import pytest

from base_harness.errors import ConfigurationError
from base_harness.providers import ModelEntry, ModelPrice, ModelTable
from base_harness.types import EffortLevel, TokenUsage

ENTRY = ModelEntry(
    model_identifier="gpt-6-2-sol",
    wire_name="gpt-6.2-sol",
    reasoning=True,
    effort_levels=(EffortLevel.LOW, EffortLevel.XHIGH),
)


def test_each_count_has_its_own_price() -> None:
    price = ModelPrice(
        input_per_million=1.0,
        output_per_million=2.0,
        cache_read_per_million=3.0,
        cache_write_per_million=4.0,
    )
    # Each count is a distinct power of ten, so a swapped price changes the result.
    usage = TokenUsage(
        input_tokens=1_000_000,
        output_tokens=100_000,
        cache_read_input_tokens=10_000,
        cache_write_input_tokens=1_000,
    )

    assert price.cost_of(usage) == pytest.approx(1.234)


@pytest.mark.parametrize("effort", [None, EffortLevel.XHIGH])
def test_a_listed_model_is_found(effort: EffortLevel | None) -> None:
    assert ModelTable([ENTRY]).entry_for("gpt-6-2-sol", effort) is ENTRY


@pytest.mark.parametrize(
    ("model", "effort", "details"),
    [
        ("claude-opus-5-5", None, {"listed_models": "gpt-6-2-sol"}),
        ("gpt-6-2-sol", EffortLevel.MAX, {"accepted_levels": "low, xhigh"}),
    ],
    ids=["unlisted_model", "unaccepted_effort"],
)
def test_a_model_the_provider_cannot_serve_is_refused(
    model: str, effort: EffortLevel | None, details: dict[str, str]
) -> None:
    with pytest.raises(ConfigurationError) as caught:
        ModelTable([ENTRY]).entry_for(model, effort)

    assert caught.value.details == details
