"""The one rule for which files hold secrets.

Contract
--------
- ``is_secret_file(path: str) -> bool``: whether the file's name is ``.env`` or starts with
  ``.env.``, whatever its case. ``.env.example`` is not secret: it lists names only.
- ``SECRET_FILE_EXCLUSIONS``: git path patterns that leave the same files out of a search.

Approvals, the restricted workspace and the search tool all use this module, so they agree.

This module does NOT read files or decide what happens to a secret one.
"""

from pathlib import PurePosixPath
from typing import Final

_EXAMPLE_NAME = ".env.example"

# A search cannot make an exception to an exclusion, so .env.example is left out too.
SECRET_FILE_EXCLUSIONS: Final = (
    ":(exclude,icase,glob)**/.env",
    ":(exclude,icase,glob)**/.env.*",
)


def is_secret_file(path: str) -> bool:
    """Whether ``path`` names a ``.env`` file."""
    name = PurePosixPath(path.replace("\\", "/")).name.lower()

    return name != _EXAMPLE_NAME and (name == ".env" or name.startswith(".env."))
