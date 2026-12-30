"""The first half of a task: the coding harness works on it in a container without a network.

Contract
--------
``async solve(task, *, docker, provider_settings, settings, minutes, folder) -> Solution``. A new
chat gets the task's text, in mode ``auto``. The agent sees only the container: not the tests, not
the reference solution, not the internet.

``Solution``: ``{patch, ending, error, estimated_cost, model_calls, context_tokens}``. ``patch`` is
all that differs from the start, new files and the agent's own commits included. Also written to
``folder``: the instruction, the conversation, the patch and the stored chat.

A time limit, a cap of the budget, or a reply that no program can use ends the work, and what was
changed until then counts, as in the benchmark's own rules. Every other error, such as no
connection or no credit, says nothing about the harness: it propagates, and there is no result.

This module does NOT grade (``grading.py`` does, in another container).
"""

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

from base_harness.errors import (
    ModelBudgetExceededError,
    ModelContextWindowExceededError,
    ModelRefusalError,
    ModelResponseInvalidError,
)
from base_harness.providers import ProviderSettings
from coding_harness.application import CodingSettings, open_coding_harness
from coding_harness.terminal.one_shot import run_once
from harness_evals.benchmark_tasks import BenchmarkTask
from harness_evals.container_workspace import open_repository
from harness_evals.docker import Container, Docker, DockerError
from harness_evals.run_records import conversation_text

_GIT_SECONDS: Final = 300
_SAVE_PATCH: Final = (
    'cd "$1" && rm -f .git/index.lock && git add -A && git diff --cached --binary --no-color "$2"'
)


@dataclass(frozen=True, slots=True)
class Solution:
    """What the agent changed, and what it took."""

    patch: bytes
    ending: Literal["finished", "time_limit", "budget", "model_error"]
    error: str | None
    estimated_cost: float
    model_calls: int
    context_tokens: int


async def solve(
    task: BenchmarkTask,
    *,
    docker: Docker,
    provider_settings: ProviderSettings,
    settings: CodingSettings,
    minutes: float,
    folder: Path,
) -> Solution:
    """Let the harness work on ``task``."""
    (folder / "instruction.md").write_text(task.instruction, encoding="utf-8", newline="\n")
    ending: Literal["finished", "time_limit", "budget", "model_error"] = "finished"
    error_text: str | None = None

    async with docker.container(task, has_network=False) as container:
        workspace = await open_repository(container)
        start = (await _git(container, "rev-parse", workspace.root, "HEAD")).decode().strip()

        async with (
            open_coding_harness(
                settings,
                provider_settings,
                workspace=workspace,
                data_folder=folder / "home",
                skill_folders=[],
            ) as harness,
            harness.open_chat(None, approval_mode="auto") as session,
        ):
            # ---- 1. Work, within the limits ----
            try:
                async with asyncio.timeout(minutes * 60):
                    await run_once(session, task.instruction, report=lambda _: None)
            except TimeoutError:
                ending = "time_limit"
            except ModelBudgetExceededError as error:
                ending, error_text = "budget", error.message
            except (
                ModelContextWindowExceededError,
                ModelRefusalError,
                ModelResponseInvalidError,
            ) as error:
                ending, error_text = "model_error", error.message

            # ---- 2. What was said, and what it cost ----
            status = await session.status()
            turns = await session.turns()

        (folder / "conversation.txt").write_text(conversation_text(turns), encoding="utf-8")

        # ---- 3. What was changed ----
        patch = await _saved_patch(container, workspace.root, start)
        (folder / "model.patch").write_bytes(patch)

    replies = [entry for turn in turns for entry in turn.entries if entry["origin"] == "model"]

    return Solution(
        patch=patch,
        ending=ending,
        error=error_text,
        estimated_cost=status.estimated_cost,
        model_calls=len(replies),
        context_tokens=status.context_tokens,
    )


async def _git(container: Container, command: str, root: str, *arguments: str) -> bytes:
    """Run git in the repository and return what it printed."""
    result = await container.run(
        ["git", "-C", root, command, *arguments], timeout_seconds=_GIT_SECONDS
    )

    if result.exit_code != 0:
        raise DockerError(f"git {command} failed: {result.errors.decode('utf-8', 'replace')}")

    return result.output


async def _saved_patch(container: Container, root: str, start: str) -> bytes:
    """Return the difference between the commit ``start`` and the files as they are now."""
    result = await container.run(
        ["bash", "-c", _SAVE_PATCH, "save", root, start], timeout_seconds=_GIT_SECONDS
    )

    if result.exit_code != 0:
        raise DockerError(f"The patch was not saved: {result.errors.decode('utf-8', 'replace')}")

    return result.output
