"""The question which provider a chat runs on, as a person answers it.

Contract under test (``provider_choice.py``, ``shipped_main_models``):
- every shipped provider is offered, with the model that does the work;
- Enter alone, text and a number that is not in the list are asked again;
- the answer is the name that belongs to the number.

``click``'s own runner types the answers. Nothing is opened, so no provider is reached.
"""

import click
from click.testing import CliRunner

from coding_harness.application import shipped_main_models
from coding_harness.terminal.provider_choice import choose_provider


@click.command()
def ask() -> None:
    click.echo(f"picked {choose_provider(shipped_main_models())}")


def test_only_a_number_from_the_list_picks_a_provider() -> None:
    models = shipped_main_models()
    number = list(models).index("local") + 1

    shown = CliRunner().invoke(ask, input=f"\nlocal\n99\n{number}\n").output

    assert all(name in shown and model in shown for name, model in models.items())
    assert shown.count("Number:") == 4
    assert shown.endswith("picked local\n")
