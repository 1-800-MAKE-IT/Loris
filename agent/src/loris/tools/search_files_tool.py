"""The ``search_files`` tool: finds files by name and lines by content, with git.

Contract
--------
- ``SearchFilesArguments``: ``{file_pattern, text_pattern}``; every file, and no text, by default.
- ``search_files_definition(workspace) -> ToolDefinition``. Without ``text_pattern`` the tool
  returns matching file names; with it, matching lines as ``path:line number:text``.
  - It covers tracked and new files. It leaves out files that git ignores (but not the agent's own
    notes, when ``file_pattern`` starts with their folder), binary files (from a
    text search) and ``.env`` files, always.
  - It works outside a git folder too, though empty files are then missing from a list of names,
    and in a folder that git ignores, where the ignore rules are switched off.
  - Long lines are cut. Over the output limit the first whole lines are kept, and a note counts
    the rest.

Errors the model can act on: an invalid pattern, a pattern that leaves the workspace, a timeout.

Git itself would search outside the workspace, through such a pattern or through a Windows folder
link (a junction). So both the pattern and the folder of every result are checked; that is what
keeps a restricted workspace closed.

This module does NOT search nested repositories, or links to folders where git sees them.
"""

import re
from typing import Final

from pydantic import Field

from base_harness.config import HarnessDataModel
from base_harness.errors import ToolExecutionError
from base_harness.tools import NoConfiguration, ToolDefinition
from base_harness.types import ToolName
from loris.tools.output_limits import whole_lines_that_fit
from loris.workspace import NOTES_FOLDER, Workspace
from loris.workspace.secret_files import SECRET_FILE_EXCLUSIONS

_TIMEOUT_SECONDS: Final = 60
_MAXIMUM_LINE_CHARACTERS: Final = 300

# A user's own setting would make every text search fail.
# A repository's own settings must not run commands or change what is searched.
_GIT: Final = (
    "git",
    *("-c", "submodule.recurse=false"),
    *("-c", "core.fsmonitor=false"),
    *("-c", "safe.bareRepository=explicit"),
)
_MATCHING_LINE: Final = re.compile(r"^([^\0\n]+)\0(\d+)[\0:](.*)$", re.MULTILINE)
_LEAVES_THE_WORKSPACE: Final = re.compile(r"^(/|[a-zA-Z]:)|(^|/)\.\.(/|$)")

_DESCRIPTION: Final = (
    "Find files by name, or search their text. Without `text_pattern` you get file names; with "
    "it, matching lines with their numbers. Files that git ignores are left out, except your "
    f"notes: `file_pattern` `{NOTES_FOLDER}`."
)


class SearchFilesArguments(HarnessDataModel):
    """The input of the ``search_files`` tool."""

    file_pattern: str = Field(
        default="**",
        min_length=1,
        description="A folder or a glob from the workspace root, such as `src/**/*.py`.",
    )
    text_pattern: str | None = Field(
        default=None, min_length=1, description="A Perl regular expression, matched per line."
    )


def search_files_definition(
    workspace: Workspace,
) -> ToolDefinition[SearchFilesArguments, NoConfiguration]:
    """Return the ``search_files`` tool over ``workspace``."""

    async def search(arguments: SearchFilesArguments, _: NoConfiguration) -> str:
        """Search with git and return what fits."""
        file_pattern = arguments.file_pattern.replace("\\", "/")

        if _LEAVES_THE_WORKSPACE.search(file_pattern):
            raise ToolExecutionError(
                "file_pattern must stay inside the workspace.",
                hint=f"Give it relative to {workspace.root}, without '..'.",
            )

        command = await _search_command(workspace, file_pattern, arguments.text_pattern)
        result = await workspace.run_program(
            [*_GIT, *command, "--", f":(glob){file_pattern}", *SECRET_FILE_EXCLUSIONS],
            timeout_seconds=_TIMEOUT_SECONDS,
        )

        if result.ending == "timed_out":
            raise ToolExecutionError("The search took too long.", hint="Narrow file_pattern.")

        # git grep ends with 1 when it finds nothing, and with more when it fails.
        if result.exit_code is not None and result.exit_code > 1:
            raise ToolExecutionError(f"The search failed: {result.output.strip()[:500]}")

        return _shown(_found(result.output, workspace, is_text=arguments.text_pattern is not None))

    return ToolDefinition(
        name=ToolName("search_files"),
        description=_DESCRIPTION,
        arguments_model=SearchFilesArguments,
        configuration_model=NoConfiguration,
        function=search,
    )


async def _search_command(
    workspace: Workspace, file_pattern: str, text_pattern: str | None
) -> list[str]:
    """Return the git command that searches this kind of folder."""
    # ---- 1. Where to look: 1 means a git folder, 0 one that git ignores, 128 no git folder ----
    if file_pattern.startswith(NOTES_FOLDER):
        kind: int | None = 0
    else:
        ignored = await workspace.run_program(
            [*_GIT, "check-ignore", "--quiet", "."], timeout_seconds=_TIMEOUT_SECONDS
        )
        kind = ignored.exit_code

    match kind:
        case 1:
            scope = ["--untracked"]
        case 0:
            scope = ["--no-index", "--no-exclude-standard"]
        case _:
            scope = ["--no-index", "--exclude-standard"]

    # ---- 2. What to look for ----
    if text_pattern is not None:
        return ["grep", *scope, "--no-color", "-z", "-n", "-I", "-P", "-e", text_pattern]

    if kind == 1:
        return ["ls-files", "-z", "--cached", "--others", "--exclude-standard", "--deduplicate"]

    return ["grep", *scope, "--no-color", "-z", "-l", "-e", ""]


def _found(output: str, workspace: Workspace, *, is_text: bool) -> list[str]:
    """Return the results in git's output that are inside the workspace, as lines."""
    # A null character ends each path, so git's own warnings cannot pass for results.
    if is_text:
        matches = [match.groups() for match in _MATCHING_LINE.finditer(output)]
        found = [(path, f"{path}:{number}:{text.rstrip()}") for path, number, text in matches]
    else:
        paths = [part.rpartition("\n")[2] for part in output.split("\0")[:-1]]
        found = [(path, path) for path in paths]

    folders = {path.rpartition("/")[0] for path, _ in found}
    inside = {folder for folder in folders if workspace.resolve(folder or ".").is_inside}

    return [line for path, line in found if path.rpartition("/")[0] in inside]


def _shown(found: list[str]) -> str:
    """Return the lines that fit, and a note on the ones that do not."""
    lines = [_cut(line) for line in found]

    if not lines:
        return "Nothing found. `*` stops at a `/`; `**/` matches folders of any depth."

    count = whole_lines_that_fit(lines)

    if count < len(lines):
        note = f"[{len(lines) - count} more lines left out; narrow the search]"
        return "\n".join([*lines[:count], note])

    return "\n".join(lines)


def _cut(line: str) -> str:
    """Return ``line``, cut when it is very long."""
    if len(line) <= _MAXIMUM_LINE_CHARACTERS:
        return line

    return f"{line[:_MAXIMUM_LINE_CHARACTERS]} [... line cut]"
