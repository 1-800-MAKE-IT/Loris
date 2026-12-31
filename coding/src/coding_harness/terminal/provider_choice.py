"""Asks which provider a chat runs on, when the command line does not say.

Contract
--------
``choose_provider(main_models) -> str``: shows the providers with a number and the model that
does the work, and returns the name of the one the user picks. ``main_models`` maps a provider's
name to that model. It asks until the answer is one of the numbers; Enter alone picks nothing,
because nobody should pay a provider by accident.

Errors: Ctrl+C and Ctrl+D raise ``click.Abort``.

This module does NOT load configuration or check that the provider can be reached.
"""

from collections.abc import Mapping

import click


def choose_provider(main_models: Mapping[str, str]) -> str:
    """Return the name of the provider the user picks."""
    names = list(main_models)
    width = max(len(name) for name in names)

    click.echo("Which model?")

    for number, name in enumerate(names, start=1):
        click.echo(f"  {number}  {name:<{width}}  {main_models[name]}")

    number = click.prompt("Number", type=click.IntRange(1, len(names)))

    return names[number - 1]
