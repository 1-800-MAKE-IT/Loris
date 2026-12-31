"""Runs the commands of an interactive chat.

Contract
--------
``SlashCommands(session, *, harness, screen, user_input)``, for one open chat, and
``async run(name, argument) -> Say | OpenChat | Leave | None``: does what the command of
``command_names.py`` says, and returns what the terminal must do next, if anything.

``/mode`` and ``/model`` without an argument are a menu. A wrong command or argument is explained
and changes nothing. Library errors propagate.

This module does NOT open chats or change the provider (``interactive_chat.py`` and ``cli.py``
do), and leaves everything about chats to ``chat_commands.py``.
"""

from collections.abc import Awaitable, Callable, Mapping

from loris.application import SMALLEST_COMPACT_AT_TOKENS, Loris, shipped_main_models
from loris.chats import ChatSession
from loris.conversation import APPROVAL_MODES
from loris.terminal.chat_commands import ChatCommands
from loris.terminal.command_names import COMMANDS, help_rows
from loris.terminal.interrupts import run_interruptible
from loris.terminal.mode_line import MODE_MEANINGS
from loris.terminal.next_step import Leave, NextChat, OpenChat, Say
from loris.terminal.screen import Screen
from loris.terminal.user_input import UserInput


class SlashCommands:
    """The commands, for one open chat."""

    def __init__(
        self, session: ChatSession, *, harness: Loris, screen: Screen, user_input: UserInput
    ) -> None:
        self._session = session
        self._harness = harness
        self._screen = screen
        self._user_input = user_input
        self._chats = ChatCommands(session, harness=harness, screen=screen, user_input=user_input)

        self._handlers: Mapping[str, Callable[[str], Awaitable[Say | NextChat | None]]] = {
            "/new": self._new,
            "/chats": self._chats.choose,
            "/rename": self._chats.rename,
            "/history": self._chats.history,
            "/branch": self._chats.branch,
            "/model": self._model,
            "/mode": self._mode,
            "/compact": self._compact,
            "/status": self._status,
            "/trace": self._trace,
            "/init": self._init,
            "/help": self._help,
            "/exit": self._exit,
        }

    async def run(self, name: str, argument: str) -> Say | NextChat | None:
        """Do what the command says."""
        if handler := self._handlers.get(name):
            return await handler(argument)

        self._screen.show_note(f"There is no command {name}. /help lists them.")
        return None

    # ---- Without an argument ----

    async def _new(self, _: str) -> OpenChat:
        return OpenChat(None)

    async def _exit(self, _: str) -> Leave:
        return Leave()

    async def _init(self, _: str) -> Say:
        return Say(self._harness.init_request())

    async def _help(self, _: str) -> None:
        self._screen.show_table(help_rows())

    async def _trace(self, _: str) -> None:
        if not self._screen.response.show_trace():
            self._screen.show_note("There is no response yet.")

    # ---- Model and mode ----

    async def _model(self, argument: str) -> OpenChat | None:
        """Go on with this chat on another provider."""
        models = shipped_main_models()
        names = list(models)
        current = self._harness.provider_name

        if not argument:
            picked = await self._user_input.pick(
                [f"{name:<10} {model}" for name, model in models.items()],
                keys={},
                start=names.index(current) if current in names else 0,
            )
            argument = names[picked.index] if picked else current

        if argument == current:
            self._screen.show_note(f"Model: {self._model_text()}.")
        elif argument not in names:
            self._screen.show_note(f"There is no {argument}; there are {', '.join(names)}.")
        else:
            return OpenChat(self._session.record, provider=argument)

        return None

    async def _mode(self, argument: str) -> None:
        """Change what needs approval."""
        options = self._session.options

        if not argument:
            picked = await self._user_input.pick(
                [f"{mode:<6} {meaning}" for mode, meaning in MODE_MEANINGS.items()],
                keys={},
                start=APPROVAL_MODES.index(options.approval_mode),
            )
            argument = APPROVAL_MODES[picked.index] if picked else options.approval_mode

        if argument in APPROVAL_MODES:
            options.approval_mode = argument
            self._screen.show_note(f"Approval mode: {argument}.")
        else:
            self._screen.show_note(f"There is no mode {argument}; {COMMANDS['/mode']}.")

    # ---- Context ----

    async def _compact(self, argument: str) -> None:
        """Shorten the conversation, or set when that happens by itself."""
        word, _, value = argument.partition(" ")

        if not argument:
            response, options = self._screen.response, self._session.options
            status = await self._session.status()
            response.begin(
                context_tokens=status.context_tokens, context_limit=options.compact_at_tokens
            )

            with response.working():
                response.show_update(await run_interruptible(self._session.compact()))
        elif word == "auto" and self._set_auto_compact(value.strip()):
            self._screen.show_note(f"{self._auto_compact_text()}.")
        else:
            smallest = f"{SMALLEST_COMPACT_AT_TOKENS:,}"
            self._screen.show_note(f"/compact auto on, off, or a size of at least {smallest}.")

    def _set_auto_compact(self, value: str) -> bool:
        """Set when a conversation is shortened by itself; return whether ``value`` was right."""
        options = self._session.options

        if value == "off":
            options.compact_at_tokens = None
        elif value == "on":
            options.compact_at_tokens = self._harness.settings.compact_at_tokens
        elif value.isdecimal() and int(value) >= SMALLEST_COMPACT_AT_TOKENS:
            options.compact_at_tokens = int(value)
        else:
            return False

        return True

    # ---- Where the chat stands ----

    async def _status(self, _: str) -> None:
        """Show where the chat stands."""
        status = await self._session.status()

        self._screen.show_table(
            [
                ("Chat", self._session.record.title or "new"),
                ("Model", self._model_text()),
                ("Context", f"{status.context_tokens:,} tokens. {self._auto_compact_text()}"),
                ("Cost", f"${status.estimated_cost:.4f} for this chat"),
                ("Mode", self._session.options.approval_mode),
            ]
        )

    def _model_text(self) -> str:
        """Return the model and who serves it."""
        model = self._harness.settings.main_model.model_identifier

        return f"{model} ({self._harness.provider_name})"

    def _auto_compact_text(self) -> str:
        """Say when a conversation is shortened by itself."""
        limit = self._session.options.compact_at_tokens

        return "Auto-compact is off" if limit is None else f"Auto-compact at {limit:,} tokens"
