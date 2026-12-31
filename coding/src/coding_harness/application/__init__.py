"""Application: settings, prompts and the place where everything is put together.

Contract
--------
Re-exports, from its modules:
- ``coding_settings.py``: ``CodingSettings``;
- ``config_files.py``: ``load_configuration``, ``shipped_main_models`` and ``secret_variables``;
- ``coding_harness.py``: ``CodingHarness`` and ``open_coding_harness``.

Layer 5 of the coding harness, its composition root: it imports every layer below. The terminal,
the one-shot command and the benchmark start here.

This package does NOT read command lines or show anything (``terminal`` and ``cli`` do).
"""

from coding_harness.application.coding_harness import CodingHarness, open_coding_harness
from coding_harness.application.coding_settings import CodingSettings
from coding_harness.application.config_files import (
    load_configuration,
    secret_variables,
    shipped_main_models,
)

__all__ = [
    "CodingHarness",
    "CodingSettings",
    "load_configuration",
    "open_coding_harness",
    "secret_variables",
    "shipped_main_models",
]
