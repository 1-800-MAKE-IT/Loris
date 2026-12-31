"""Puts the coding harness together, and opens chats in it.

Contract
--------
- ``open_loris(settings, provider_settings, *, workspace, data_folder, skill_folders,
  event_sinks=())``:
  an async context manager that yields a ``Loris``. It loads the prompts and skills,
  opens the provider and the stored chats of ``data_folder``, and builds the agents. Everything is
  closed at the end. ``skill_folders`` are added to the shipped skills. ``event_sinks`` get every
  event of every agent.
- ``Loris``:
  - ``chat_options(approval_mode=None) -> ChatOptions``: what the settings file says, with another
    mode if one is given;
  - ``open_chat(record, options)``: an async context manager that yields a ``ChatSession``, locked
    to this process. ``record`` of ``None`` starts a new chat. A stored chat goes on with this
    provider, whichever it had;
  - ``rename_chat(record, title)`` and ``delete_chat(record)``: for a chat that is not open;
  - ``init_request() -> str``: the message that asks for an ``AGENTS.md``;
  - ``chats() -> tuple[ChatRecord, ...]``: those of this workspace, last changed first.

Errors: ``ConfigurationError`` for a model the provider does not list, a missing Tavily key, or a
skill name used twice; ``ModelAuthenticationError`` for a missing provider key. All come before
any model is called.

This module does NOT run turns (``ChatSession`` does) or decide which agents there are
(``agents.py`` does).
"""

import os
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from base_harness.errors import ConfigurationError
from base_harness.models import ModelClient
from base_harness.observability import EventDispatcher, EventSink
from base_harness.prompts import PromptLibrary
from base_harness.prompts.prompt_library import default_prompt_directory
from base_harness.providers import ProviderSettings, build_model_provider
from base_harness.runtime import RunSettings
from base_harness.skills import LoadSkillTool, Skill, load_skill_catalogue
from base_harness.tools import AgentTool
from base_harness.types import PromptName, SkillName
from loris.application.agents import main_dependencies, system_prompt
from loris.application.config_files import TAVILY_KEY_VARIABLE
from loris.application.loris_settings import LorisSettings
from loris.chats import (
    ChatOptions,
    ChatRecord,
    ChatSession,
    ChatStorage,
    TurnLimits,
    new_chat_record,
    open_chat_storage,
    title_from,
)
from loris.conversation import ApprovalMode, ChatDependencies
from loris.tools import coding_tools
from loris.workspace import Workspace

_PACKAGE_FOLDER: Final = Path(__file__).parents[1]
# Enough for whole arguments: a trace reads them.
_PREVIEW_CHARACTERS: Final = 100_000


@dataclass(frozen=True, slots=True)
class Loris:
    """Everything that is open, ready for chats."""

    settings: LorisSettings
    provider_name: str
    storage: ChatStorage
    dependencies: ChatDependencies
    prompts: PromptLibrary
    skills: Mapping[SkillName, Skill]

    def chat_options(self, approval_mode: ApprovalMode | None = None) -> ChatOptions:
        """Return what a chat starts with."""
        settings = self.settings

        return ChatOptions(
            approval_mode or settings.approval_mode,
            settings.compact_at_tokens if settings.auto_compact else None,
        )

    @asynccontextmanager
    async def open_chat(
        self, record: ChatRecord | None, options: ChatOptions
    ) -> AsyncIterator[ChatSession]:
        """Open a stored chat, or a new one."""
        workspace = self.dependencies.workspace
        model = {
            "provider_name": self.provider_name,
            "model_identifier": self.settings.main_model.model_identifier,
        }
        chat = (
            new_chat_record(workspace=workspace.root, **model)
            if record is None
            else record.model_copy(update=model)
        )
        text = await system_prompt("main_system", self.prompts, workspace, self.skills)

        with self.storage.lock(chat.chat_identifier):
            yield ChatSession(
                chat,
                storage=self.storage,
                dependencies=self.dependencies,
                system_prompt=text,
                limits=TurnLimits(RunSettings(), self.settings.turn_budget),
                options=options,
            )

    async def chats(self) -> tuple[ChatRecord, ...]:
        """Return the chats of this workspace."""
        return await self.storage.chats_of(self.dependencies.workspace.root)

    async def rename_chat(self, record: ChatRecord, title: str) -> None:
        """Give a chat another title."""
        with self.storage.lock(record.chat_identifier):
            await self.storage.save(record.model_copy(update={"title": title_from(title)}))

    async def delete_chat(self, record: ChatRecord) -> None:
        """Remove a chat for good."""
        await self.storage.delete(record.chat_identifier)

    def init_request(self) -> str:
        """Return the message that asks for the project's instruction file."""
        return self.prompts.render(PromptName("init_request"), {}).text


@asynccontextmanager
async def open_loris(
    settings: LorisSettings,
    provider_settings: ProviderSettings,
    *,
    workspace: Workspace,
    data_folder: Path,
    skill_folders: Sequence[Path],
    event_sinks: Sequence[EventSink] = (),
) -> AsyncIterator[Loris]:
    """Open everything a chat needs, and close it at the end."""
    prompts = PromptLibrary([_PACKAGE_FOLDER / "prompt_templates", default_prompt_directory()])
    skills = _load_skills([_PACKAGE_FOLDER / "skills", *skill_folders])
    web_search_key = _tavily_key() if settings.web_search else None
    events = EventDispatcher(event_sinks, max_preview_characters=_PREVIEW_CHARACTERS)

    async with (
        build_model_provider(provider_settings) as provider,
        open_chat_storage(data_folder) as storage,
    ):
        model_client = ModelClient(provider, events)

        for model in (settings.main_model, settings.explorer_model, settings.gate_model):
            model_client.require_supported(model)

        own_tools: list[AgentTool] = [
            *coding_tools(workspace, web_search_key=web_search_key),
            LoadSkillTool(tuple(skills.values())),
        ]
        dependencies = main_dependencies(
            settings,
            own_tools=own_tools,
            workspace=workspace,
            skills=skills,
            model_client=model_client,
            prompts=prompts,
            events=events,
        )

        yield Loris(settings, provider.provider_name, storage, dependencies, prompts, skills)


def _load_skills(folders: Sequence[Path]) -> Mapping[SkillName, Skill]:
    """Return the skills of every folder."""
    skills: dict[SkillName, Skill] = {}

    for folder in folders:
        for name, skill in load_skill_catalogue(folder).items():
            if name in skills:
                raise ConfigurationError(f"There are two skills named '{name}', one in {folder}.")

            skills[name] = skill

    return skills


def _tavily_key() -> str:
    """Return the Tavily key from the environment."""
    key = os.environ.get(TAVILY_KEY_VARIABLE)

    if not key:
        raise ConfigurationError(
            f"web_search is on, but {TAVILY_KEY_VARIABLE} is not set.",
            hint="Set it, or turn web_search off in the settings file.",
        )

    return key
