"""The ``coding-harness`` command.

Contract
--------
- ``main``: the click group.
  - ``chat [--provider NAME] [--settings FILE] [--mode ask|edits|auto]``: an interactive chat about
    the current folder. Without ``--provider`` it asks which one, at every start. It needs a real
    terminal; scripts use ``run``.
  - ``run TASK --provider NAME [--settings FILE] [--mode ask|edits|auto] [--json]``: does one
    task in the current folder. The answer goes to standard output, progress to standard error.
    ``--json`` prints a ``OneShotResult``.
- Exit codes: 0 when done; 1 for an error the user can act on, shown as its message and hint; 2
  for a wrong command line; 130 for Ctrl+C.

No provider is a default: nobody should pay a provider they did not pick. Keys come from the
environment. Chats are kept in ``~/.coding-harness``, or in the folder that the variable
``CODING_HARNESS_HOME`` names. A project's own skills are in its ``.coding-harness/skills``.

This module does NOT hold any behaviour of a chat: it reads the command line, opens the harness
and hands over.
"""

import asyncio
import os
import sys
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Final, cast

import click
from rich.console import Console

from base_harness.errors import HarnessError
from coding_harness.application import (
    CodingHarness,
    load_configuration,
    open_coding_harness,
    secret_variables,
    shipped_main_models,
)
from coding_harness.conversation import ApprovalMode
from coding_harness.terminal.interactive_chat import chat_in_terminal
from coding_harness.terminal.one_shot import run_once
from coding_harness.terminal.provider_choice import choose_provider
from coding_harness.terminal.screen import Screen
from coding_harness.terminal.slash_commands import COMMANDS
from coding_harness.terminal.tool_text import printable
from coding_harness.terminal.user_input import UserInput
from coding_harness.workspace import LocalWorkspace

_PROVIDER_HELP: Final = "A shipped provider, such as anthropic, or a .yaml file."

_settings_option = click.option(
    "--settings",
    "settings_path",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="A settings file instead of the shipped one.",
)
_mode_option = click.option(
    "--mode",
    type=click.Choice(["ask", "edits", "auto"]),
    default="ask",
    show_default=True,
    help="What needs approval: commands and edits, only commands, or nothing.",
)


@click.group()
def main() -> None:
    """A lean coding agent for the terminal."""
    # A Windows console may not be UTF-8, and a model may write anything.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]


@main.command()
@click.argument("task")
@click.option("--provider", required=True, help=_PROVIDER_HELP)
@_settings_option
@_mode_option
@click.option("--json", "as_json", is_flag=True, help="Print the result as JSON.")
def run(task: str, provider: str, settings_path: Path | None, mode: str, as_json: bool) -> None:
    """Do one TASK in the current folder and print the answer."""

    async def do_task() -> None:
        async with (
            _opened_harness(provider, settings_path) as harness,
            harness.open_chat(None, approval_mode=cast(ApprovalMode, mode)) as session,
        ):
            result = await run_once(session, task, report=lambda line: click.echo(line, err=True))

        click.echo(result.model_dump_json(indent=2) if as_json else printable(result.reply))

    with _readable_errors():
        asyncio.run(do_task())


@main.command()
@click.option("--provider", help=f"{_PROVIDER_HELP} Asked for when left out.")
@_settings_option
@_mode_option
def chat(provider: str | None, settings_path: Path | None, mode: str) -> None:
    """Chat about the current folder."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise click.UsageError("chat needs a terminal; use run in scripts.")

    if settings_path is not None and provider is None:
        raise click.UsageError("--settings names the models of one provider; add --provider.")

    async def do_chat(chosen_provider: str) -> None:
        async with _opened_harness(chosen_provider, settings_path) as harness:
            await chat_in_terminal(
                harness,
                screen=Screen(Console()),
                user_input=UserInput(
                    history_file=_data_folder() / "input_history", command_names=list(COMMANDS)
                ),
                approval_mode=cast(ApprovalMode, mode),
            )

    with _readable_errors():
        asyncio.run(do_chat(provider or choose_provider(shipped_main_models())))


# ---- Shared by the commands ----


def _data_folder() -> Path:
    """Return the folder that keeps the chats."""
    home = os.environ.get("CODING_HARNESS_HOME")

    return Path(home) if home else Path.home() / ".coding-harness"


@asynccontextmanager
async def _opened_harness(
    provider: str, settings_path: Path | None
) -> AsyncIterator[CodingHarness]:
    """Open the harness for the current folder."""
    provider_settings, settings = load_configuration(provider, settings_path)
    folder = Path.cwd()
    project_skills = folder / ".coding-harness" / "skills"

    async with open_coding_harness(
        settings,
        provider_settings,
        workspace=LocalWorkspace(folder, hidden_variables=secret_variables(provider_settings)),
        data_folder=_data_folder(),
        skill_folders=[project_skills] if project_skills.is_dir() else [],
    ) as harness:
        yield harness


@contextmanager
def _readable_errors() -> Iterator[None]:
    """Show an error the user can act on without a stack trace."""
    try:
        yield
    except (KeyboardInterrupt, click.Abort):  # click raises its own at a question.
        click.echo("Interrupted.", err=True)
        sys.exit(130)
    except HarnessError as error:
        click.echo(f"Error: {error.message}", err=True)

        if error.hint:
            click.echo(f"Hint: {error.hint}", err=True)

        sys.exit(1)
    except (ValueError, OSError) as error:  # An invalid configuration file, or one not found.
        click.echo("\n".join([f"Error: {error}", *getattr(error, "__notes__", [])]), err=True)
        sys.exit(1)
