"""A whole suite: solved, graded, explained and compared, with a fake model and a fake Docker.

Contract under test (``suite_run.py``, ``solving.py``, ``grading.py``, ``diagnosis.py``,
``report.py``):
- the patch holds new, binary and committed changes, and is graded in a new container;
- a finished task is not run again; a task that reached a limit is graded too;
- no task starts that could pass the suite's cost limit, and an outage leaves no result;
- the reference patch passes and an empty one fails, without a model;
- each failure is explained once, and never one of a scored suite before the harness is final.
"""

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest

from base_harness.errors import ConfigurationError, ModelAuthenticationError
from base_harness.testing import (
    FakeModelServer,
    ScriptedPolicy,
    SimulatedError,
    SimulatedResponse,
    WireSurface,
    authentication_failed,
    emit_output_reply,
    text_reply,
    tool_use_reply,
)
from coding_harness.application import load_configuration
from harness_evals.diagnosis import diagnose_run
from harness_evals.docker import Docker
from harness_evals.evaluation_settings import (
    BENCHMARK_CODING_SETTINGS,
    load_evaluation_settings,
)
from harness_evals.report import report_text
from harness_evals.run_records import RunRecord, results_of
from harness_evals.suite_run import SuiteRun, check_suite, run_suite

FIX = (
    "echo fixed > answer.txt; git config user.email x; git config user.name x; "
    "git commit -qam fix; printf '\\0\\377\\n' > new.bin"
)
DIAGNOSIS = {
    "root_cause": "It stopped before it changed anything.",
    "category": "incomplete_change",
    "severity": "high",
    "evidence": ["2. model: Nothing to do."],
    "general_fix": None,
}

type RunMaker = Callable[..., SuiteRun]


@pytest.fixture
def make_run(tmp_path: Path, benchmark: Path, docker: Docker) -> RunMaker:
    def make(server: FakeModelServer, label: str = "first", **changes: Any) -> SuiteRun:
        provider_settings, settings = load_configuration("anthropic", BENCHMARK_CODING_SETTINGS)
        address = server.base_url_for(WireSurface.ANTHROPIC)
        suites = {"development": ("one", "two")}
        budget = settings.turn_budget.model_copy(update=changes.pop("caps", {}))
        return SuiteRun(
            benchmark_folder=benchmark,
            docker=docker,
            evaluation=load_evaluation_settings().model_copy(update={"suites": suites, **changes}),
            provider_settings=provider_settings.model_copy(update={"base_url": address}),
            record=RunRecord(
                label=label,
                suite="development",
                harness_commit="a" * 40,
                provider="anthropic",
                settings=settings.model_copy(update={"turn_budget": budget}),
            ),
            folder=tmp_path / "runs" / label,
            keeps_images=False,
            report=lambda _: None,
        )

    return make


def server_with(
    *replies: SimulatedResponse | SimulatedError,
) -> FakeModelServer:
    return FakeModelServer(ScriptedPolicy(list(replies)))


async def diagnose(run: SuiteRun, *, scored: Sequence[str] = ()) -> None:
    await diagnose_run(
        run.folder,
        benchmark_folder=run.benchmark_folder,
        evaluation=run.evaluation.model_copy(update={"scored_suites": tuple(scored)}),
        provider_settings=run.provider_settings,
        harness_is_frozen=False,
        report=run.report,
    )


async def test_a_suite_from_start_to_report(
    make_run: RunMaker, docker_log: Callable[[], list[list[str]]]
) -> None:
    fix = tool_use_reply("bash", {"command": FIX})
    replies = [fix, text_reply("Done."), text_reply("Nothing to do."), emit_output_reply(DIAGNOSIS)]

    with server_with(*replies) as server:
        run = make_run(server)
        await run_suite(run)
        first, second = await run_suite(run)  # Nothing is left to do.
        await diagnose(run)
        await diagnose(run)

    server.journal.assert_no_failures()
    assert (first.passed, first.ending, first.model_calls) == (True, "finished", 2)
    assert (second.passed, second.ending, second.model_calls) == (False, "finished", 1)
    assert len(server.journal.requests) == 4

    networks = [entry[entry.index("--network") + 1] for entry in docker_log() if entry[0] == "run"]
    assert networks == ["none", "bridge"] * 2
    assert "--> bash" in (run.folder / "one" / "conversation.txt").read_text(encoding="utf-8")
    assert "answer: broken" in (run.folder / "two" / "grader.txt").read_text(encoding="utf-8")
    assert "It stopped" in (run.folder / "two" / "diagnosis.json").read_text(encoding="utf-8")
    assert not (run.folder / "one" / "diagnosis.json").exists()
    assert "1 of 2 passed" in report_text(run.folder)
    assert "fixed" not in report_text(run.folder, run.folder)

    with pytest.raises(ConfigurationError, match="stay unread"):
        await diagnose(run, scored=["development"])


async def test_a_task_that_reaches_its_cap_is_graded_and_costs_stop_a_suite(
    make_run: RunMaker,
) -> None:
    with server_with(tool_use_reply("bash", {"command": FIX}), text_reply("unused")) as server:
        run = make_run(server, caps={"max_model_calls": 1}, suite_cost_limit=0.25)
        [result] = await run_suite(run)

    assert (result.passed, result.ending) == (True, "budget")
    assert len(server.journal.requests) == 1
    assert [item.identifier for item in results_of(run.folder)] == ["one"]


async def test_an_outage_leaves_no_result(make_run: RunMaker) -> None:
    with server_with(authentication_failed()) as server:
        run = make_run(server)
        with pytest.raises(ModelAuthenticationError):
            await run_suite(run)

    assert results_of(run.folder) == ()


async def test_the_benchmark_checks_itself(make_run: RunMaker, docker_home: Path) -> None:
    with server_with() as server:
        run = make_run(server)
        assert await check_suite(run)
        repository = docker_home / "images" / "registry_image_tag" / "app"
        (repository / "answer.txt").write_text("fixed", encoding="utf-8")
        (repository / "new.bin").touch()  # Now even an empty patch passes.
        assert not await check_suite(run)

    assert server.journal.requests == ()


def test_the_shipped_suites_share_no_project() -> None:
    evaluation = load_evaluation_settings()
    projects = {
        name: {identifier.split("__")[0] for identifier in identifiers}
        for name, identifiers in evaluation.suites.items()
    }

    assert not projects["scored"] & (projects["development"] | projects["practice"])
    assert {name: len(items) for name, items in evaluation.suites.items()} == {
        "development": 6,
        "practice": 1,
        "scored": 10,
    }
