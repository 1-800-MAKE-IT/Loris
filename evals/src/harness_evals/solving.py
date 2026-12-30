"""The first half of a task: the coding harness works on it in a container without a network.

Contract
--------
``async solve(task, *, docker, provider_settings, settings, minutes, folder) -> Attempt``. A new
chat gets the task's text, in mode ``auto``. The agent sees only the container: not the tests, not
the reference solution, not the internet.

It writes to ``folder``: the instruction, the stored chat, the conversation, ``model.patch`` with
all that was changed, and last ``attempt.json``. Whatever stops the work, the conversation and
``attempt.json`` are written, because they were paid for.

A time limit, a cap of the budget, or a reply that no program can use ends the work, and what was
changed until then counts, as in the benchmark's own rules. Every other error, and Ctrl+C, says
nothing about the harness: the attempt is recorded as ``stopped``, and the error propagates.

This module does NOT grade (``grading.py`` does, in another container).
"""

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from base_harness.errors import (
    ModelBudgetExceededError,
    ModelContextWindowExceededError,
    ModelRefusalError,
    ModelResponseInvalidError,
)
from base_harness.providers import ProviderSettings
from coding_harness.application import CodingSettings, open_coding_harness
from coding_harness.chats import ChatSession
from coding_harness.terminal.one_shot import run_once
from coding_harness.workspace import Workspace
from harness_evals.benchmark_tasks import BenchmarkTask
from harness_evals.container_workspace import open_repository
from harness_evals.conversation_text import conversation_text
from harness_evals.docker import Docker, DockerError
from harness_evals.repository_changes import patch_between, snapshot
from harness_evals.run_records import ATTEMPT_FILE, Attempt, Ending, write_record


async def solve(
    task: BenchmarkTask,
    *,
    docker: Docker,
    provider_settings: ProviderSettings,
    settings: CodingSettings,
    minutes: float,
    folder: Path,
) -> Attempt:
    """Let the harness work on ``task``."""
    (folder / "instruction.md").write_text(task.instruction, encoding="utf-8", newline="\n")

    async with docker.container(task, has_network=False) as container:
        workspace = await open_repository(container)
        start = await snapshot(container, workspace.root)

        if start is None:
            raise DockerError(f"git cannot read the repository of {task.identifier}.")

        async with _opened_chat(settings, provider_settings, workspace, folder) as session:
            started_at = time.monotonic()
            ending: Ending = "stopped"
            error: str | None = None

            try:
                ending, error = await _work(session, task.instruction, minutes)
                patch = await patch_between(container, workspace.root, start)

                if patch is None:
                    error = "The agent left a repository that git cannot read."

                (folder / "model.patch").write_bytes(patch or b"")
            except BaseException:
                ending = "stopped"
                raise
            finally:
                attempt = await _recorded_attempt(
                    session, ending, error, time.monotonic() - started_at, folder
                )

    return attempt


@asynccontextmanager
async def _opened_chat(
    settings: CodingSettings,
    provider_settings: ProviderSettings,
    workspace: Workspace,
    folder: Path,
) -> AsyncIterator[ChatSession]:
    """Open a new chat over the container's repository."""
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
        yield session


async def _work(
    session: ChatSession, instruction: str, minutes: float
) -> tuple[Ending, str | None]:
    """Give the agent the task, and return how it ended."""
    try:
        async with asyncio.timeout(minutes * 60):
            await run_once(session, instruction, report=lambda _: None)
    except TimeoutError:
        return "time_limit", None
    except ModelBudgetExceededError as error:
        return "budget", error.message
    except (
        ModelContextWindowExceededError,
        ModelRefusalError,
        ModelResponseInvalidError,
    ) as error:
        return "model_error", error.message

    return "finished", None


async def _recorded_attempt(
    session: ChatSession, ending: Ending, error: str | None, seconds: float, folder: Path
) -> Attempt:
    """Write the conversation and what the attempt took."""
    status = await session.status()
    turns = await session.turns()
    replies = [entry for turn in turns for entry in turn.entries if entry["origin"] == "model"]
    attempt = Attempt(
        ending=ending,
        error=error,
        estimated_cost=status.estimated_cost,
        model_calls=len(replies),
        context_tokens=status.context_tokens,
        solve_seconds=seconds,
    )

    (folder / "conversation.txt").write_text(conversation_text(turns), encoding="utf-8")
    write_record(folder / ATTEMPT_FILE, attempt)

    return attempt
