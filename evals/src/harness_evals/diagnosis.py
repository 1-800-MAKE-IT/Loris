"""Lets an agent find out why a task failed.

Contract
--------
- ``FailureDiagnosis``: the agent's structured answer; the fields are described on the class.
- ``async diagnose_run(run_folder, *, benchmark_folder, evaluation, provider_settings,
  harness_is_frozen, report)``: one agent for each failed task without a ``diagnosis.json``, one
  at a time. Each answer is written there.

The agent reads the task's folder with the coding harness's own ``read_file`` and
``search_files``, kept inside that folder, and can change nothing. It gets the reference patch,
which the coding agent never sees. Each has its own budget; one that reaches it is reported and
left without a diagnosis.

Errors: ``ConfigurationError`` for a scored suite, unless ``harness_is_frozen``: reading those
failures while the harness is still being changed would tune it on the tasks that measure it.

This module does NOT change the harness or group the causes: that takes a person's judgement.
"""

import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Final, Literal

from pydantic import Field

from base_harness.agents import AgentDependencies, AgentSettings, ReactAgent
from base_harness.config import HarnessDataModel
from base_harness.errors import (
    AgentIterationLimitError,
    ConfigurationError,
    ModelBudgetExceededError,
)
from base_harness.models import ModelClient
from base_harness.observability import EventDispatcher
from base_harness.prompts import PromptLibrary
from base_harness.providers import ProviderSettings, build_model_provider
from base_harness.runtime import RunSettings, build_root_runnable_config
from base_harness.tools import ToolBindingSettings, ToolRegistry
from base_harness.types import PromptName, new_thread_id
from coding_harness.tools import reading_tool_definitions
from coding_harness.workspace import LocalWorkspace, RestrictedWorkspace
from harness_evals.benchmark_tasks import short_name
from harness_evals.evaluation_settings import EvaluationSettings
from harness_evals.run_records import RUN_FILE, RunRecord, read_record, results_of, write_record

DIAGNOSIS_FILE: Final = "diagnosis.json"

_PROMPT_FOLDER: Final = Path(__file__).parent / "prompt_templates"
_MAXIMUM_MODEL_CALLS: Final = 20
_RECURSION_LIMIT: Final = 200


class FailureDiagnosis(HarnessDataModel):
    """Why a task failed, and what would help on others."""

    root_cause: str = Field(description="The first cause, in one to three sentences.")
    category: Literal[
        "misread_task",
        "did_not_find_code",
        "wrong_change",
        "incomplete_change",
        "did_not_verify",
        "tool_problem",
        "harness_bug",
        "limit_reached",
        "bad_task",
    ]
    severity: Literal["low", "medium", "high"] = Field(
        description="How much this cause would hurt work on other projects."
    )
    evidence: list[str] = Field(description="Quotes from the files, with the entry's number.")
    general_fix: str | None = Field(description="Null when no change would help other projects.")


async def diagnose_run(
    run_folder: Path,
    *,
    benchmark_folder: Path,
    evaluation: EvaluationSettings,
    provider_settings: ProviderSettings,
    harness_is_frozen: bool,
    report: Callable[[str], None],
) -> None:
    """Explain each failure of a run."""
    record = read_record(run_folder / RUN_FILE, RunRecord)

    if record.suite in evaluation.scored_suites and not harness_is_frozen:
        raise ConfigurationError(
            f"The failures of the suite '{record.suite}' stay unread while the harness changes.",
            hint="Once it is final, use --harness-is-frozen.",
        )

    events = EventDispatcher([], max_preview_characters=400)

    async with build_model_provider(provider_settings) as provider:
        model_client = ModelClient(provider, events)

        for result in results_of(run_folder):
            folder = run_folder / short_name(result.identifier)

            if result.passed or (folder / DIAGNOSIS_FILE).is_file():
                continue

            solution = benchmark_folder / "tasks" / result.identifier / "solution"
            shutil.copyfile(solution / "gold_patch.diff", folder / "reference.patch")

            try:
                diagnosis = await _diagnose(folder, evaluation, model_client, events)
            except (ModelBudgetExceededError, AgentIterationLimitError) as error:
                report(f"{result.identifier}: no diagnosis: {error.message}")
                continue

            write_record(folder / DIAGNOSIS_FILE, diagnosis)
            report(f"{result.identifier}: {diagnosis.severity}, {diagnosis.category}")
            report(f"  {diagnosis.root_cause}")


async def _diagnose(
    folder: Path,
    evaluation: EvaluationSettings,
    model_client: ModelClient,
    events: EventDispatcher,
) -> FailureDiagnosis:
    """Explain one failure."""
    workspace = RestrictedWorkspace(LocalWorkspace(folder, hidden_variables=()))
    definitions = reading_tool_definitions(workspace)

    agent = ReactAgent(
        AgentSettings(
            name="failure_investigator",
            description="It explains why a coding agent failed a task.",
            model=evaluation.diagnosis_model,
            system_prompt=PromptName("diagnosis_system"),
            tools=tuple(ToolBindingSettings(name=tool.name) for tool in definitions),
            max_model_calls=_MAXIMUM_MODEL_CALLS,
        ),
        output_model=FailureDiagnosis,
        dependencies=AgentDependencies(
            model_client=model_client,
            prompts=PromptLibrary([_PROMPT_FOLDER]),
            tool_registry=ToolRegistry(definitions),
            provided_tool_configurations={},
            skills={},
            events=events,
            git_commit=None,
        ),
        saves_progress=False,
    )
    config = build_root_runnable_config(
        thread_id=new_thread_id(),
        run_settings=RunSettings(),
        budget_settings=evaluation.diagnosis_budget,
        recursion_limit=_RECURSION_LIMIT,
    )

    return (await agent.run("Find out why the agent failed this task.", config)).output
