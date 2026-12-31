"""``EvaluationSettings``: which tasks are run, and the limits on time and money.

Contract
--------
- ``EvaluationSettings(HarnessSettings)``, strict and frozen, from ``configs/evaluation.yaml``:
  - ``benchmark_sha256``: of the file with the tasks, as ``fetch`` writes it;
  - ``suites``: the task identifiers of each suite. They were chosen before any run;
  - ``scored_suites``: those that may not be diagnosed while the harness is being changed;
  - ``grade_minutes``: the limit for the tests of one task. Solving has none: the caps of the coding
    settings end it, so a slow model is measured by what it does and not by its speed;
  - ``suite_cost_limit``: in USD; no task starts that could pass it;
  - ``diagnosis_model`` and ``diagnosis_budget``: for one failure.
- ``load_evaluation_settings()`` and ``BENCHMARK_CODING_SETTINGS``: the shipped files; the second
  is how the coding harness is set up for a run, its cost limit for one task included.

This module does NOT read the benchmark (``benchmark_tasks.py`` does).
"""

from pathlib import Path
from typing import Final

from pydantic import Field

from base_harness.config import HarnessSettings, load_settings
from base_harness.models import ModelSettings
from base_harness.runtime import RunBudgetSettings

_CONFIG_FOLDER: Final = Path(__file__).parent / "configs"

BENCHMARK_CODING_SETTINGS: Final = _CONFIG_FOLDER / "coding_haiku.yaml"


class EvaluationSettings(HarnessSettings):
    """The suites, and the limits of a run."""

    benchmark_sha256: str = Field(description="The tasks that the suites were chosen from.")
    suites: dict[str, tuple[str, ...]] = Field(description="Task identifiers per suite.")
    scored_suites: tuple[str, ...] = Field(description="Not to be diagnosed during tuning.")
    grade_minutes: float = Field(gt=0, description="The limit for the tests of one task.")
    suite_cost_limit: float = Field(gt=0, description="USD for a whole suite.")
    diagnosis_model: ModelSettings = Field(description="The model that explains failures.")
    diagnosis_budget: RunBudgetSettings = Field(description="The caps for one failure.")


def load_evaluation_settings() -> EvaluationSettings:
    """Load the shipped settings."""
    return load_settings(_CONFIG_FOLDER / "evaluation.yaml", EvaluationSettings)
