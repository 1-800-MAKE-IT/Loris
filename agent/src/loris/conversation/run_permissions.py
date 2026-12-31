"""What a run may do on its own, carried in its config so that every subagent has the same limits.

Contract
--------
- ``ApprovalMode``, from the most careful to the freest, and ``APPROVAL_MODES`` in that order:
  - ``"plan"``: reads only. Nothing is changed and no command runs;
  - ``"ask"``: every change and every command is asked about;
  - ``"edits"``: changing files in the workspace is free, commands are asked about;
  - ``"auto"``: nothing is asked about. For a container, or a folder that can be lost.
- ``RunPermissions``: a frozen, slotted dataclass:
  - ``mode``;
  - ``compact_at_tokens``: the size at which a conversation is shortened, or ``None`` for never;
  - ``allowed_commands``: the exact commands that the user always allows in this chat;
  - ``decisions``: the user's answers to what was asked last, by ``question_identifier``.
- ``with_permissions(config, permissions) -> RunnableConfig``: a new config that carries them.
- ``read_permissions(config) -> RunPermissions``. ``ConfigurationError`` when there are none, so a
  run without limits cannot start by mistake.

Why in the config and not in the state: a subagent's graph has a state of its own but inherits
the config. So one answer of the user reaches whoever asked, however deep it is.

This module does NOT decide what needs approval (``permissions.py`` does).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Final, Literal

from langchain_core.runnables import RunnableConfig
from langchain_core.runnables.config import patch_config

from base_harness.errors import ConfigurationError
from loris.conversation.chat_state import ApprovalDecision

type ApprovalMode = Literal["plan", "ask", "edits", "auto"]

APPROVAL_MODES: Final[tuple[ApprovalMode, ...]] = ("plan", "ask", "edits", "auto")

_PERMISSIONS_KEY: Final = "loris_permissions"


@dataclass(frozen=True, slots=True)
class RunPermissions:
    """The limits of one run, the same for the agent and its subagents."""

    mode: ApprovalMode
    compact_at_tokens: int | None
    allowed_commands: tuple[str, ...] = ()
    decisions: Mapping[str, ApprovalDecision] = field(default_factory=dict)


def with_permissions(config: RunnableConfig, permissions: RunPermissions) -> RunnableConfig:
    """Return ``config`` with ``permissions`` in it."""
    return patch_config(config, configurable={_PERMISSIONS_KEY: permissions})


def read_permissions(config: RunnableConfig) -> RunPermissions:
    """Return the permissions of this run."""
    permissions = config.get("configurable", {}).get(_PERMISSIONS_KEY)

    if not isinstance(permissions, RunPermissions):
        raise ConfigurationError("The run has no permissions in its config.")

    return permissions
