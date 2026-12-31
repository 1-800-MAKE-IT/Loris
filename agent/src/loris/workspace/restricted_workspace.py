"""``RestrictedWorkspace``: a read-only view of a workspace, for agents nobody supervises.

Contract
--------
``class RestrictedWorkspace(workspace: Workspace)`` is a ``Workspace`` that:
- answers ``root``, ``platform``, ``is_disposable``, ``resolve`` and ``run_program`` as
  ``workspace`` does;
- ``read_file``: only for a path inside the root that is not a secret file;
- ``write_file`` and ``run_script``: never.

Errors: ``ToolExecutionError``, saying what is not allowed, so the model can go on without it.

``run_program`` stays because the search tool needs it. No tool lets a model choose the program,
so the limits hold as long as only the read and search tools are built over this class.
"""

from collections.abc import Sequence

from base_harness.errors import ToolExecutionError
from loris.workspace.workspace import ProgramResult, ResolvedPath, Workspace


class RestrictedWorkspace:
    """A workspace that can only be read, and only inside its root."""

    def __init__(self, workspace: Workspace) -> None:
        self._workspace = workspace

    @property
    def root(self) -> str:
        """The folder, absolute."""
        return self._workspace.root

    @property
    def platform(self) -> str:
        """What the model is told the machine is."""
        return self._workspace.platform

    @property
    def is_disposable(self) -> bool:
        """Whether nothing is lost when the whole machine is."""
        return self._workspace.is_disposable

    def resolve(self, path: str) -> ResolvedPath:
        """Return ``path`` as an absolute path, with its links followed."""
        return self._workspace.resolve(path)

    async def run_program(
        self, arguments: Sequence[str], *, timeout_seconds: float
    ) -> ProgramResult:
        """Run one program without a shell."""
        return await self._workspace.run_program(arguments, timeout_seconds=timeout_seconds)

    async def read_file(self, path: str) -> bytes:
        """Return the content of a file inside the root that holds no secrets."""
        resolved = self.resolve(path)

        if not resolved.is_inside or resolved.is_secret:
            raise ToolExecutionError(
                f"You may not read {path}.",
                hint="Read files inside the workspace, except .env files.",
            )

        return await self._workspace.read_file(path)

    # ---- What it never does ----

    async def run_script(self, script: str, *, timeout_seconds: float) -> ProgramResult:  # noqa: ARG002
        """Refuse."""
        raise ToolExecutionError("You may not run commands.", hint="Read and search files.")

    async def write_file(self, path: str, content: bytes) -> None:  # noqa: ARG002
        """Refuse."""
        raise ToolExecutionError("You may not change files.", hint="Report what should change.")
