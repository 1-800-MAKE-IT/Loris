"""A whole suite: solved, graded, explained and compared, with a fake model and a fake Docker.

Contract under test (``suite_run.py``, ``solving.py``, ``grading.py``, ``diagnosis.py``,
``report.py``):
- the patch is the agent's new, binary and committed changes only, and is graded in a new container;
- a patch that does not apply is a failure, not a fault;
- a finished task is not run again; a task that reached a limit is graded too;
- no task starts that could pass the suite's cost limit;
- the reference patch passes and an empty one fails, without a model;
- each failure is explained once, and never one of a scored suite before the harness is final.
"""

from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from base_harness.errors import ConfigurationError
from base_harness.testing import (
    FakeModelServer,
    ScriptedPolicy,
    emit_output_reply,
    text_reply,
    tool_use_reply,
)
from harness_evals.benchmark_check import check_suite
from harness_evals.diagnosis import diagnose_run
from harness_evals.evaluation_settings import (
    load_evaluation_settings,
)
from harness_evals.report import report_text
from harness_evals.run_records import results_of
from harness_evals.suite_run import SuiteRun, run_suite

type RunMaker = Callable[..., SuiteRun]


DIAGNOSIS = {
    "root_cause": "It stopped before it changed anything.",
    "category": "incomplete_change",
    "severity": "high",
    "evidence": ["2. model: Nothing to do."],
    "general_fix": None,
}


async def diagnose(run: SuiteRun, *, scored: Sequence[str] = ()) -> None:
    await diagnose_run(
        run.folder,
        benchmark_file=run.benchmark_file,
        evaluation=run.evaluation.model_copy(update={"scored_suites": tuple(scored)}),
        provider_settings=run.provider_settings,
        harness_is_frozen=False,
        report=run.report,
    )


async def test_a_suite_from_start_to_report(
    make_run: RunMaker, fix: str, docker_log: Callable[[], list[list[str]]]
) -> None:
    replies = [
        tool_use_reply("bash", {"command": fix}),
        text_reply("Done."),
        text_reply("Nothing to do."),
        emit_output_reply(DIAGNOSIS),
    ]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        run = make_run(server)
        await run_suite(run)
        first, second = await run_suite(run)  # Nothing is left to do.
        await diagnose(run)
        await diagnose(run)

    server.journal.assert_no_failures()
    assert (first.passed, first.attempt.ending, first.attempt.model_calls) == (True, "finished", 2)
    assert (second.passed, second.attempt.ending, second.attempt.model_calls) == (
        False,
        "finished",
        1,
    )
    assert len(server.journal.requests) == 4

    networks = [entry[entry.index("--network") + 1] for entry in docker_log() if entry[0] == "run"]
    assert networks == ["none", "bridge", "none"] * 2  # Solve, test, judge.
    assert "--> bash" in (run.folder / "one" / "conversation.txt").read_text(encoding="utf-8")
    assert "answer: broken" in (run.folder / "two" / "tests.txt").read_text(encoding="utf-8")
    assert "It stopped" in (run.folder / "two" / "diagnosis.json").read_text(encoding="utf-8")
    assert not (run.folder / "one" / "diagnosis.json").exists()
    assert "1 of 2 passed" in report_text(run.folder)
    assert "fixed" not in report_text(run.folder, run.folder)

    with pytest.raises(ConfigurationError, match="stay unread"):
        await diagnose(run, scored=["development"])


async def test_a_task_that_reaches_its_cap_is_graded_and_costs_stop_a_suite(
    make_run: RunMaker,
    fix: str,
) -> None:
    with FakeModelServer(
        ScriptedPolicy([tool_use_reply("bash", {"command": fix}), text_reply("unused")])
    ) as server:
        run = make_run(server, caps={"max_model_calls": 1}, suite_cost_limit=0.25)
        [result] = await run_suite(run)

    assert (result.passed, result.attempt.ending) == (True, "budget")
    assert len(server.journal.requests) == 1
    assert [item.identifier for item in results_of(run.folder)] == ["one"]


async def test_the_patch_is_only_what_the_agent_changed(
    make_run: RunMaker, fix: str, docker_home: Path
) -> None:
    repository = docker_home / "images" / "registry_image_tag" / "testbed"
    (repository / "of the image.txt").write_text("not committed", encoding="utf-8")
    command = f"{fix}; git init -q scratch; git config diff.noprefix true"
    replies = [tool_use_reply("bash", {"command": command}), text_reply("Done."), text_reply("No.")]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        run = make_run(server)
        first, _ = await run_suite(run)

    patch = (run.folder / "one" / "model.patch").read_bytes()
    assert first.passed
    assert b"diff --git a/answer.txt b/answer.txt" in patch
    assert b"GIT binary patch" in patch
    assert b"of the image" not in patch


async def test_a_patch_that_does_not_apply_is_a_failure(
    make_run: RunMaker, docker_home: Path
) -> None:
    repository = docker_home / "images" / "registry_image_tag" / "testbed"
    (repository / ".gitignore").write_text("built.txt", encoding="utf-8")
    (repository / "built.txt").write_text("is in the image", encoding="utf-8")
    replies = [tool_use_reply("bash", {"command": "rm .gitignore"}), text_reply("Done.")]

    with FakeModelServer(ScriptedPolicy([*replies, text_reply("No.")])) as server:
        run = make_run(server)
        first, _ = await run_suite(run)

    assert not first.passed
    assert "already exists" in (run.folder / "one" / "grader.txt").read_text(encoding="utf-8")


async def test_the_benchmark_checks_itself(make_run: RunMaker, docker_home: Path) -> None:
    with FakeModelServer(ScriptedPolicy([])) as server:
        run = make_run(server)
        assert await check_suite(run)
        repository = docker_home / "images" / "registry_image_tag" / "testbed"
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
