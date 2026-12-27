"""The run budget: caps on model calls, tokens and estimated cost for one run.

Contract
--------
Public names:
- ``RunBudgetSettings(HarnessSettings)``, strict and frozen, with four optional caps,
  each defaulting to ``None`` (no cap on that dimension):
  - ``max_model_calls: int | None`` (at least 1);
  - ``max_input_tokens: int | None`` (at least 1; total input, cache included);
  - ``max_output_tokens: int | None`` (at least 1);
  - ``max_estimated_cost: float | None`` (greater than 0; estimated with the injected
    provider's price table).
  A call is refused once a cap is reached. What a call uses is known only afterwards, so
  the last call can pass a token or cost cap.

Inputs and outputs: it is runtime configuration (``RuntimeSettings.run_budget`` in
``composition``). ``build_root_runnable_config`` gives each run a fresh
``runtime.RunBudgetLedger`` built from it, which every model call of the run passes
through: subagents and gate calls included.

Errors: invalid data fails validation through ``base_harness.config`` (a cap below its
minimum, a wrong type, an unknown key).

Invariants: these fields are the only definition of the budget defaults; the runtime's
own budget is required on ``RuntimeSettings.run_budget``, not defaulted here.

This module does NOT enforce the budget (``runtime.RunBudgetLedger`` does) and does NOT
know prices.
"""

from pydantic import Field

from base_harness.config import HarnessSettings


class RunBudgetSettings(HarnessSettings):
    """Per-run caps; ``None`` on a field means no cap on that dimension."""

    max_model_calls: int | None = Field(
        default=None,
        ge=1,
        description="Model calls per run; None means no cap.",
    )
    max_input_tokens: int | None = Field(
        default=None,
        ge=1,
        description="Stop once a run has used this much input, cache included; None: no cap.",
    )
    max_output_tokens: int | None = Field(
        default=None,
        ge=1,
        description="Stop once a run has used this many output tokens; None: no cap.",
    )
    max_estimated_cost: float | None = Field(
        default=None,
        gt=0,
        description="Stop once a run's estimated cost reaches this; None: no cap.",
    )
