"""Application: settings, prompts and the place where everything is put together.

Contract
--------
Re-exports, from its modules:
- ``loris_settings.py``: ``LorisSettings`` and ``SMALLEST_COMPACT_AT_TOKENS``;
- ``config_files.py``: ``load_configuration``, ``shipped_main_models`` and ``secret_variables``;
- ``loris.py``: ``Loris`` and ``open_loris``.

Layer 5 of the coding harness, its composition root: it imports every layer below. The terminal,
the one-shot command and the benchmark start here.

This package does NOT read command lines or show anything (``terminal`` and ``cli`` do).
"""

from loris.application.config_files import (
    load_configuration,
    secret_variables,
    shipped_main_models,
)
from loris.application.loris import Loris, open_loris
from loris.application.loris_settings import SMALLEST_COMPACT_AT_TOKENS, LorisSettings

__all__ = [
    "SMALLEST_COMPACT_AT_TOKENS",
    "Loris",
    "LorisSettings",
    "load_configuration",
    "open_loris",
    "secret_variables",
    "shipped_main_models",
]
