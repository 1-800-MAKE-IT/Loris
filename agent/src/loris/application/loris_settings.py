"""``LorisSettings``: how the coding harness works, whichever provider serves it.

Contract
--------
``LorisSettings(HarnessSettings)``, strict and frozen. Every key is required, so a settings file
shows everything that is in force:
- ``main_model`` and ``explorer_model``: the ``ModelSettings`` of the agent and of its search
  subagent. Both models must be in the provider file;
- ``approval_mode``: what the agent asks about, unless the command line says otherwise: ``plan``,
  ``ask``, ``edits`` or ``auto`` (``conversation/run_permissions.py``);
- ``compact_at_tokens``: the size at which a conversation is shortened, at least 20,000: a
  shortened one can still hold that much of the user's own words;
- ``turn_budget``: the caps of one turn, subagent and approvals included;
- ``web_search``: whether the agent has the ``web_search`` tool, which needs ``TAVILY_API_KEY``.

The files are in ``configs/settings/``, one per shipped provider file.

This module does NOT load files (``config_files.py`` does).
"""

from pydantic import Field

from base_harness.config import HarnessSettings
from base_harness.models import ModelSettings
from base_harness.runtime import RunBudgetSettings
from loris.conversation import ApprovalMode


class LorisSettings(HarnessSettings):
    """The settings of the coding harness."""

    main_model: ModelSettings = Field(description="The model that does the work.")
    explorer_model: ModelSettings = Field(description="The model that searches for it; cheap.")
    approval_mode: ApprovalMode = Field(description="What needs approval at the start.")
    compact_at_tokens: int = Field(ge=20_000, description="When a conversation is shortened.")
    turn_budget: RunBudgetSettings = Field(description="Caps per turn (cost safety).")
    web_search: bool = Field(description="Whether the agent can search the web with Tavily.")
