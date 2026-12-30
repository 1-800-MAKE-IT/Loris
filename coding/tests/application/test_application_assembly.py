"""The shipped files, and what the main agent is told, without any model call.

Contract under test (``application/``, ``prompt_templates/``, ``configs/``):
- every shipped provider has settings that name its models, and opens;
- the fixed part of every request, prompt and tool descriptions, stays under 3,000 tokens;
- the prompt holds the project's own instructions, cut when they are long, and its skills;
- without any instructions, the prompt says nothing about them;
- a skill name used twice, a missing Tavily key and an unknown provider are clear errors.
"""

import json
from pathlib import Path

import pytest

import coding_harness
from base_harness.errors import ConfigurationError
from base_harness.runtime import RunBudgetSettings
from coding_harness.application import (
    CodingHarness,
    load_configuration,
    open_coding_harness,
    secret_variables,
)
from coding_harness.application.project_context import project_context
from coding_harness.workspace import LocalWorkspace

PROVIDERS = sorted(
    path.stem
    for path in (Path(coding_harness.__file__).parent / "configs" / "providers").glob("*.yaml")
)


async def fixed_part(harness: CodingHarness) -> str:
    """Return the system prompt and the tool descriptions as one text."""
    async with harness.open_chat(None, approval_mode="ask") as session:
        state = await session._thread.state()  # what the model gets is not public
    tools = [
        (tool.name, tool.description, dict(tool.input_schema))
        for tool in harness.dependencies.tool_descriptions
    ]
    return state["system_prompt"] + json.dumps(tools)


@pytest.mark.parametrize("provider", PROVIDERS)
async def test_every_shipped_provider_opens_with_a_lean_prompt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, provider: str
) -> None:
    provider_settings, settings = load_configuration(provider, None)
    for name in secret_variables(provider_settings):
        monkeypatch.setenv(name, "fake-key")

    async with open_coding_harness(
        settings.model_copy(update={"web_search": True}),
        provider_settings,
        workspace=LocalWorkspace(tmp_path, hidden_variables=()),
        data_folder=tmp_path / "home",
        skill_folders=[],
    ) as harness:
        text = await fixed_part(harness)

    assert "- debugging: " in text
    assert "Project instructions" not in text
    assert len(text) / 4 < 3_000
    assert settings.turn_budget != RunBudgetSettings()


async def test_the_projects_instructions_are_found_and_cut(tmp_path: Path) -> None:
    workspace = LocalWorkspace(tmp_path, hidden_variables=())
    assert (await project_context(workspace))["project_instructions"] == ""

    (tmp_path / "CLAUDE.md").write_text("Second choice.", encoding="utf-8")
    assert (await project_context(workspace))["project_instructions"] == "Second choice."

    (tmp_path / "AGENTS.md").write_text("a" * 9_000, encoding="utf-8")
    text = (await project_context(workspace))["project_instructions"]
    assert text == "a" * 8_000 + "\n\n[Cut here; the rest is in AGENTS.md.]"


async def test_wrong_configurations_are_explained(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    skill = tmp_path / "skills" / "debugging" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("---\nname: debugging\ndescription: x\n---\nBody", encoding="utf-8")
    provider_settings, settings = load_configuration("anthropic", None)

    async def open_with(web_search: bool, skill_folders: list[Path]) -> None:
        async with open_coding_harness(
            settings.model_copy(update={"web_search": web_search}),
            provider_settings,
            workspace=LocalWorkspace(tmp_path, hidden_variables=()),
            data_folder=tmp_path / "home",
            skill_folders=skill_folders,
        ):
            pass

    with pytest.raises(ConfigurationError, match="two skills named 'debugging'"):
        await open_with(web_search=False, skill_folders=[tmp_path / "skills"])
    with pytest.raises(ConfigurationError, match="TAVILY_API_KEY is not set"):
        await open_with(web_search=True, skill_folders=[])
    with pytest.raises(ConfigurationError, match="no provider 'claude'"):
        load_configuration("claude", None)
    with pytest.raises(ConfigurationError, match="needs a settings file"):
        load_configuration("mine.yaml", None)
