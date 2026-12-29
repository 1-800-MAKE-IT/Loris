"""Unit test for ``harness_evals.judge``.

Contract under test
-------------------
``judge_task`` gives the judge the question, every expected fact on its own line and the
report as JSON with sorted keys, so the same case always renders the same text.

A repeated ``case_id`` is refused.
``JudgeVerdict`` is exercised end to end by ``test_evals_cli.py``.
"""

import pytest
from pydantic import ValidationError

from base_harness.agents import AgentSettings
from base_harness.models import ModelSettings
from base_harness.types import PromptName
from harness_evals.judge import judge_task
from harness_evals.suite_settings import EvalSuiteSettings, GoldenCase

JUDGE = AgentSettings(
    name="judge",
    description="Scores a report.",
    model=ModelSettings(model_identifier="claude-sonnet-5-6"),
    system_prompt=PromptName("judge_system"),
)


def test_the_judge_task_lists_every_fact_and_the_report() -> None:
    case = GoldenCase(
        case_id="units",
        question="Which region leads?",
        expected_facts=("South leads.", "South sold 188."),
    )

    task = judge_task(case, {"title": "Units", "summary": "South."})

    assert task == (
        "Question: Which region leads?\n\n"
        "Expected facts:\n- South leads.\n- South sold 188.\n\n"
        'Report (JSON):\n{\n  "summary": "South.",\n  "title": "Units"\n}'
    )


def test_a_repeated_case_id_is_refused() -> None:
    case = GoldenCase(case_id="units", question="Which?", expected_facts=("South.",))

    with pytest.raises(ValidationError, match="Every case_id must be unique"):
        EvalSuiteSettings(cases=(case, case), judge=JUDGE)
