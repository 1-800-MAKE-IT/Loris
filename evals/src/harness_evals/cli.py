"""The ``harness-evals`` command.

Contract
--------
- ``fetch --benchmark FILE``: downloads the tasks into this file, about 9 MB.
- ``run --suite NAME --benchmark FILE --label NAME [--provider NAME] [--settings FILE]
  [--check] [--keep-images]``: solves and grades a suite into ``<runs>/<label>``, then prints its
  report. ``--check`` grades the reference and empty patches instead, and calls no model.
- ``diagnose --label NAME --benchmark FILE [--provider NAME] [--harness-is-frozen]``.
- ``report --label NAME [--against NAME]``.

``--benchmark`` is the file that ``fetch`` wrote. Runs are kept in ``evals/runs`` of this
repository, which git ignores. Keys come from the environment.

``run`` refuses to start when the harness has changes that are not committed: a result must
belong to a version that can be looked up. ``--check`` does not measure the harness, so it does not.

Exit codes: 0 when done, 1 for an error the user can act on or a check that failed, 130 for Ctrl+C.

This module does NOT hold any behaviour of a run.
"""

import asyncio
import sys
from collections.abc import Coroutine
from pathlib import Path
from typing import Any, Final

import click

from base_harness.config import load_settings
from base_harness.errors import ConfigurationError, HarnessError
from base_harness.prompts import git_commit_of
from harness_evals.benchmark_check import check_suite
from harness_evals.benchmark_tasks import download_tasks
from harness_evals.diagnosis import diagnose_run
from harness_evals.docker import Docker
from harness_evals.evaluation_settings import (
    BENCHMARK_CODING_SETTINGS,
    load_evaluation_settings,
)
from harness_evals.report import report_text
from harness_evals.run_records import RunRecord
from harness_evals.suite_run import SuiteRun, run_suite
from loris.application import LorisSettings, load_configuration

_REPOSITORY: Final = Path(__file__).parents[3]
_RUNS: Final = _REPOSITORY / "evals" / "runs"
_FILE = click.Path(exists=True, dir_okay=False, path_type=Path)

_benchmark_option = click.option("--benchmark", required=True, type=_FILE, help="The tasks.")
_label_option = click.option("--label", required=True, help="The name of the run.")
_provider_option = click.option("--provider", default="anthropic", show_default=True)


@click.group()
def main() -> None:
    """Measure the coding harness on SWE-bench Verified."""


@main.command()
@click.option("--benchmark", required=True, type=click.Path(path_type=Path), help="A new file.")
def fetch(benchmark: Path) -> None:
    """Download the tasks."""
    _run_readably(download_tasks(benchmark, load_evaluation_settings().benchmark_sha256))


@main.command()
@click.option("--suite", required=True, type=click.Choice(["development", "practice", "scored"]))
@_benchmark_option
@_label_option
@_provider_option
@click.option("--settings", type=_FILE, default=BENCHMARK_CODING_SETTINGS, help="A settings file.")
@click.option("--check", is_flag=True, help="Check the benchmark itself, without any model.")
@click.option("--keep-images", is_flag=True, help="Do not remove each image after its task.")
def run(
    suite: str,
    benchmark: Path,
    label: str,
    provider: str,
    settings: Path,
    *,
    check: bool,
    keep_images: bool,
) -> None:
    """Solve and grade a suite."""

    async def do_run() -> None:
        provider_settings, _ = load_configuration(provider, settings)
        suite_run = SuiteRun(
            benchmark_file=benchmark,
            docker=Docker(),
            evaluation=load_evaluation_settings(),
            provider_settings=provider_settings,
            record=RunRecord(
                label=label,
                suite=suite,
                harness_commit=_harness_commit(must_be_clean=not check),
                provider=provider,
                settings=load_settings(settings, LorisSettings),
            ),
            folder=_RUNS / label,
            keeps_images=keep_images,
            report=click.echo,
        )

        if not check:
            await run_suite(suite_run)
            click.echo(report_text(_RUNS / label))
        elif not await check_suite(suite_run):
            sys.exit(1)

    _run_readably(do_run())


@main.command()
@_label_option
@_benchmark_option
@_provider_option
@click.option("--harness-is-frozen", is_flag=True, help="Needed for a scored suite.")
def diagnose(label: str, benchmark: Path, provider: str, *, harness_is_frozen: bool) -> None:
    """Explain each failure of a run."""

    async def do_diagnose() -> None:
        await diagnose_run(
            _RUNS / label,
            benchmark_file=benchmark,
            evaluation=load_evaluation_settings(),
            provider_settings=load_configuration(provider, BENCHMARK_CODING_SETTINGS)[0],
            harness_is_frozen=harness_is_frozen,
            report=click.echo,
        )

    _run_readably(do_diagnose())


@main.command()
@_label_option
@click.option("--against", help="The label of an earlier run.")
def report(label: str, against: str | None) -> None:
    """Print the results of a run."""
    click.echo(report_text(_RUNS / label, None if against is None else _RUNS / against))


# ---- Shared by the commands ----


def _harness_commit(*, must_be_clean: bool) -> str:
    """Return the harness's commit; a dirty one is refused when it matters."""
    commit = git_commit_of(_REPOSITORY)

    if commit is None:
        raise ConfigurationError("The harness's commit could not be read.")

    if must_be_clean and commit.endswith("dirty"):
        raise ConfigurationError("The harness has uncommitted changes.", hint="Commit them first.")

    return commit


def _run_readably(work: Coroutine[Any, Any, None]) -> None:
    """Run ``work``; show an error the user can act on without a stack trace."""
    try:
        asyncio.run(work)
    except KeyboardInterrupt:
        click.echo("Interrupted. The same command goes on from here.", err=True)
        sys.exit(130)
    except HarnessError as error:
        click.echo(f"Error: {error.message}\nHint: {error.hint}", err=True)
        sys.exit(1)
