"""Saves what an agent changed in a repository, as one patch.

Contract
--------
- ``async snapshot(container, root) -> str | None``: git's identifier of all files as they are
  now, tracked or new, without those that git ignores. ``None`` when git cannot read the
  repository any more. Nothing the agent can see is changed: it uses an index of its own.
- ``async patch_between(container, root, start) -> bytes | None``: the difference between the
  snapshot ``start`` and now, with binary files. ``None`` as above.

Comparing two snapshots, instead of the last commit, keeps the agent's own commits in the patch,
and keeps files out that the image already had without ever committing them.

This module does NOT apply patches (``grading.py`` does).
"""

from typing import Final

from harness_evals.docker import Container

_GIT_SECONDS: Final = 300

# A file that git cannot add, such as an empty repository inside this one, is left out.
_SNAPSHOT: Final = """
cd "$1" || exit 1
index=$(mktemp) && cp "$(git rev-parse --git-path index)" "$index" || exit 1
export GIT_INDEX_FILE="$index"
git add --all --ignore-errors >/dev/null 2>&1
git write-tree
"""


async def snapshot(container: Container, root: str) -> str | None:
    """Return the identifier of all files as they are now."""
    result = await container.run(
        ["bash", "-c", _SNAPSHOT, "snapshot", root], timeout_seconds=_GIT_SECONDS
    )

    return result.output.decode("ascii").strip() if result.exit_code == 0 else None


async def patch_between(container: Container, root: str, start: str) -> bytes | None:
    """Return the difference between ``start`` and now."""
    now = await snapshot(container, root)

    if now is None:
        return None

    # Unlike `git diff`, this ignores the settings an agent may have changed.
    result = await container.run(
        ["git", "-C", root, "diff-tree", "-r", "-p", "--binary", "--no-renames", start, now],
        timeout_seconds=_GIT_SECONDS,
    )

    return result.output if result.exit_code == 0 else None
