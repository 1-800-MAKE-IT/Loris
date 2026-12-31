"""Finds and loads the two configuration files of a run: the provider and the settings.

Contract
--------
- ``load_configuration(provider, settings_path) -> tuple[ProviderSettings, CodingSettings]``.
  ``provider`` is the name of a shipped file (``anthropic``) or the path of another one, ending
  in ``.yaml``. ``settings_path`` of ``None`` takes the shipped settings of the same name.
- ``shipped_main_models() -> dict[str, str]``: each shipped provider with its main model, by name.
- ``secret_variables(provider_settings) -> frozenset[str]``: the names of the environment
  variables that hold a key: that of the provider, of every shipped provider and of Tavily. The
  commands of the agent never see them.
- ``TAVILY_KEY_VARIABLE``.

Errors: ``ConfigurationError`` for a name that is not shipped, or a provider file of the user's
own without settings, since nothing says which of its models to use. An invalid file raises the
loader's own error, which names the file and the key.

This module does NOT read a key; the provider does, from the environment.
"""

from pathlib import Path
from typing import Final

from base_harness.config import load_settings
from base_harness.errors import ConfigurationError
from base_harness.providers import ProviderSettings, ProviderSettingsDocument
from coding_harness.application.coding_settings import CodingSettings

TAVILY_KEY_VARIABLE: Final = "TAVILY_API_KEY"

_CONFIG_FOLDER: Final = Path(__file__).parents[1] / "configs"
_PROVIDER_FOLDER: Final = _CONFIG_FOLDER / "providers"
_SETTINGS_FOLDER: Final = _CONFIG_FOLDER / "settings"


def load_configuration(
    provider: str, settings_path: Path | None
) -> tuple[ProviderSettings, CodingSettings]:
    """Load the provider file and the settings that go with it."""
    is_path = provider.endswith(".yaml")

    if not is_path and provider not in _shipped_names():
        raise ConfigurationError(
            f"There is no provider '{provider}'.",
            hint=f"Use one of {', '.join(_shipped_names())}, or the path of a .yaml file.",
        )

    if is_path and settings_path is None:
        raise ConfigurationError(
            "A provider file of your own needs a settings file.",
            hint=f"Copy one from {_SETTINGS_FOLDER} and name your models in it.",
        )

    provider_path = Path(provider) if is_path else _PROVIDER_FOLDER / f"{provider}.yaml"

    return (
        load_settings(provider_path, ProviderSettingsDocument).provider,
        load_settings(settings_path or _SETTINGS_FOLDER / f"{provider}.yaml", CodingSettings),
    )


def shipped_main_models() -> dict[str, str]:
    """Return the main model of every shipped provider."""
    return {
        name: load_configuration(name, None)[1].main_model.model_identifier
        for name in _shipped_names()
    }


def secret_variables(provider_settings: ProviderSettings) -> frozenset[str]:
    """Return the names of the variables that hold a key."""
    shipped = [
        load_settings(path, ProviderSettingsDocument).provider
        for path in _PROVIDER_FOLDER.glob("*.yaml")
    ]
    names = [
        settings.api_key_environment_variable
        for settings in (provider_settings, *shipped)
        if settings.kind != "bedrock"
    ]

    return frozenset(name for name in names if name is not None) | {TAVILY_KEY_VARIABLE}


def _shipped_names() -> list[str]:
    """Return the names of the shipped provider files."""
    return sorted(path.stem for path in _PROVIDER_FOLDER.glob("*.yaml"))
