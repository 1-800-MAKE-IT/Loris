"""``LorisSettings``: how the coding harness works, whichever provider serves it.

Contract
--------
``LorisSettings(HarnessSettings)``, strict and frozen. Every key is required, so a settings file
shows everything that is in force:
- ``main_model``, ``explorer_model`` and ``gate_model``: the ``ModelSettings`` of the agent and its
  worker, of its search subagent, and of the check that every subagent's work goes through. All
  must be in the provider file;
- ``worker_max_replies``: after so many replies a worker stops, finished or not;
- ``approval_mode``: what the agent asks about, unless the command line says otherwise: ``plan``,
  ``ask``, ``edits`` or ``auto`` (``conversation/run_permissions.py``);
- ``auto_compact``: whether a long conversation is shortened by itself, and
  ``compact_at_tokens``: the size at which it is, at least ``SMALLEST_COMPACT_AT_TOKENS``: a
  shortened one can still hold that much of the user's own words;
- ``turn_budget``: the caps of one turn, subagents and approvals included;
- ``web_search``: whether the agent has the ``web_search`` tool, which needs ``TAVILY_API_KEY``.

The files are in ``configs/settings/``, one per shipped provider file.

This module does NOT load files (``config_files.py`` does).
"""

from typing import Final

from pydantic import Field

from base_harness.config import HarnessSettings
from base_harness.models import ModelSettings
from base_harness.runtime import RunBudgetSettings
from loris.conversation import ApprovalMode

SMALLEST_COMPACT_AT_TOKENS: Final = 20_000


class LorisSettings(HarnessSettings):
    """The settings of the coding harness."""

    main_model: ModelSettings = Field(description="The model that does the work.")
    explorer_model: ModelSettings = Field(description="The model that searches for it; cheap.")
    gate_model: ModelSettings = Field(description="The model that checks subagents' work.")
    worker_max_replies: int = Field(ge=1, description="Replies of a worker for one task.")
    approval_mode: ApprovalMode = Field(description="What needs approval at the start.")
    auto_compact: bool = Field(description="Whether a long conversation is shortened by itself.")
    compact_at_tokens: int = Field(
        ge=SMALLEST_COMPACT_AT_TOKENS, description="When a conversation is shortened."
    )
    turn_budget: RunBudgetSettings = Field(description="Caps per turn (cost safety).")
    web_search: bool = Field(description="Whether the agent can search the web with Tavily.")
