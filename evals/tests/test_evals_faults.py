"""What was paid for is never lost, and a fault that is not the harness's never becomes a score.

Contract under test (``suite_run.py``, ``run_records.py``, ``docker.py``):
- an attempt that was stopped keeps its conversation, counts towards the cost limit of the suite,
  and is made again;
- a fault of Docker while grading leaves the task ungraded; the next run only grades it, without
  a model;
- a container or image that cannot be removed changes nothing.
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from base_harness.errors import ModelAuthenticationError
from base_harness.testing import (
    FakeModelServer,
    ScriptedPolicy,
    SimulatedError,
    SimulatedResponse,
    authentication_failed,
    text_reply,
    tool_use_reply,
)
from harness_evals.docker import DockerError
from harness_evals.run_records import money_spent, results_of
from harness_evals.suite_run import SuiteRun, run_suite

type RunMaker = Callable[..., SuiteRun]


async def test_a_stopped_attempt_is_kept_counted_and_made_again(make_run: RunMaker) -> None:
    look = tool_use_reply("bash", {"command": "ls"})
    replies: list[SimulatedResponse | SimulatedError] = [
        look,
        authentication_failed(),
        text_reply("Done."),
        text_reply("Done."),
    ]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        run = make_run(server)
        with pytest.raises(ModelAuthenticationError):
            await run_suite(run)
        stopped_cost = money_spent(run.folder)
        assert results_of(run.folder) == ()
        results = await run_suite(run)

    kept = run.folder / "one-stopped-1"
    assert "--> bash" in (kept / "conversation.txt").read_text(encoding="utf-8")
    assert stopped_cost > 0
    assert money_spent(run.folder) == pytest.approx(
        stopped_cost + sum(result.attempt.estimated_cost for result in results)
    )


@pytest.mark.parametrize("broken", ["eval.sh", '"--interactive", "--network"', '^."build"'])
async def test_a_fault_while_grading_is_not_a_failure_and_costs_nothing(
    make_run: RunMaker, fix: str, docker_home: Path, broken: str
) -> None:
    replies = [tool_use_reply("bash", {"command": fix}), text_reply("Done."), text_reply("No.")]

    with FakeModelServer(ScriptedPolicy(replies)) as server:
        run = make_run(server)
        (docker_home / "broken.txt").write_text(broken, encoding="utf-8")
        with pytest.raises(DockerError):
            await run_suite(run)
        assert results_of(run.folder) == ()

        # From now on only the removal of containers and images fails, which must not matter.
        (docker_home / "broken.txt").write_text(r'^\["(rm|image)"', encoding="utf-8")
        first, second = await run_suite(run)

    assert (first.passed, second.passed) == (True, False)
    assert len(server.journal.requests) == 3
