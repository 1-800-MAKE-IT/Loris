"""The command ``/model``: goes on with the same chat on another provider.

Contract
--------
- ``async change_model(argument, *, session, harness, screen, user_input) -> OpenChat | None``:
  ``argument`` is the name of a shipped provider; without one, the user picks from a menu. Returns
  the chat to open there, or ``None`` when nothing changes, which is explained.
- ``model_text(harness) -> str``: the model that works now, and who serves it.

A chat that is over the other provider's ``compact_at_tokens`` stays where it is. Its next message
would shorten it, and for that all of it is sent to a model that may not hold as much.

This module does NOT open the provider (``interactive_chat.py`` does).
"""

from loris.application import Loris, load_configuration, shipped_main_models
from loris.chats import ChatSession
from loris.terminal.next_step import OpenChat
from loris.terminal.screen import Screen
from loris.terminal.user_input import UserInput


async def change_model(
    argument: str,
    *,
    session: ChatSession,
    harness: Loris,
    screen: Screen,
    user_input: UserInput,
) -> OpenChat | None:
    """Return this chat, to be opened on another provider."""
    models = shipped_main_models()
    names = list(models)
    current = harness.provider_name

    # ---- 1. Which provider ----
    if not argument:
        picked = await user_input.pick(
            [f"{name:<10} {model}" for name, model in models.items()],
            keys={},
            start=names.index(current) if current in names else 0,
        )
        argument = names[picked.index] if picked else current

    if argument == current:
        screen.show_note(f"Model: {model_text(harness)}.")
        return None

    if argument not in names:
        screen.show_note(f"There is no {argument}; there are {', '.join(names)}.")
        return None

    # ---- 2. Whether the chat fits ----
    limit = load_configuration(argument, None)[1].compact_at_tokens
    size = (await session.status()).context_tokens

    if size > limit:
        screen.show_note(f"{argument} takes chats up to {limit:,} tokens, and this has {size:,}.")
        screen.show_note("Shorten it first: /compact.")
        return None

    return OpenChat(session.record, provider=argument)


def model_text(harness: Loris) -> str:
    """Return the model and who serves it."""
    return f"{harness.settings.main_model.model_identifier} ({harness.provider_name})"
