"""Architecture tests: the import layers and the restricted imports.

Contract under test
-------------------
- ``LIBRARY_LAYERS`` enforces the layer table of ``src/base_harness/README.md``. A library package
  may import a package in a lower layer, a same-layer package only for the pairs in
  ``SAME_LAYER_IMPORTS``, and ``providers`` only if it is in ``PROVIDER_IMPORTERS``.
  The side package ``testing`` imports only the standard library and nothing in the
  library imports it; the data package ``prompt_templates`` (read through
  ``importlib.resources``) imports nothing and is imported by nothing; the root
  ``base_harness/__init__.py`` imports no subpackage. A package missing from the table
  fails, so a new package must be placed in a layer first.
- Imports are found with ``ast`` anywhere in a file (also inside functions and
  ``TYPE_CHECKING`` blocks). Relative imports are rejected, so the check cannot be
  bypassed; ``from base_harness import x`` counts as importing package ``x``.
- ``RESTRICTED_IMPORTS``: ``yaml`` only in ``config/settings_loading.py`` (all trees);
  the vendors' SDKs (``anthropic``, ``openai``, ``boto3``, ``botocore``) only in ``providers/``
  (library source); the library never
  imports ``coding_harness`` or ``base_harness.testing``; only ``evals/`` imports
  ``harness_evals``; the coding harness's source never
  imports ``base_harness.testing``, though its tests may.
- ``CODING_PACKAGES``, lowest layer first: a package of the coding harness imports only the
  packages before it.
"""

import ast
import sys

import pytest

LIBRARY_LAYERS: dict[str, int] = {
    "errors": 0,
    "types": 0,
    "config": 1,
    "providers": 2,
    "observability": 2,
    "runtime": 2,
    "checkpointing": 2,
    "models": 3,
    "prompts": 3,
    "tools": 3,
    "tool_library": 3,
    "skills": 4,
    "agents": 5,
    "composition": 6,
}
SAME_LAYER_IMPORTS = {("types", "errors"), ("tool_library", "tools")}
PROVIDER_IMPORTERS = {"models", "composition"}
SIDE_PACKAGE = "testing"
DATA_PACKAGE = "prompt_templates"
ROOT_PACKAGE = "<root>"

LIBRARY_PREFIX = "src/base_harness/"
CODING_PREFIX = "coding/src/coding_harness/"
CODING_PACKAGES = ("workspace", "tools", "conversation", "chats", "application", "terminal")
EVERY_TREE = ("",)

# (imported module, path prefixes scanned, path prefixes allowed to import it)
RESTRICTED_IMPORTS = [
    ("yaml", EVERY_TREE, ("src/base_harness/config/settings_loading.py",)),
    ("anthropic", (LIBRARY_PREFIX,), ("src/base_harness/providers/",)),
    ("openai", (LIBRARY_PREFIX,), ("src/base_harness/providers/",)),
    ("boto3", (LIBRARY_PREFIX,), ("src/base_harness/providers/",)),
    ("botocore", (LIBRARY_PREFIX,), ("src/base_harness/providers/",)),
    ("coding_harness", (LIBRARY_PREFIX,), ()),
    ("harness_evals", (LIBRARY_PREFIX, "coding/"), ()),
    ("base_harness.testing", (LIBRARY_PREFIX,), ("src/base_harness/testing/",)),
    ("base_harness.testing", ("coding/src/",), ()),
]


# ---- Reading imports ----


def imported_modules(path: str, text: str) -> list[str]:
    """Absolute dotted names imported anywhere in ``text``; relative imports fail."""
    modules: list[str] = []

    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)

        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path}:{node.lineno}: use an absolute import"
            module = node.module or ""
            modules.append(module)

            # ``from base_harness import config`` imports the package ``config``.
            if module == "base_harness":
                modules.extend(f"base_harness.{alias.name}" for alias in node.names)

    return modules


def library_package(path: str) -> str:
    """The subpackage a library file belongs to, or ``<root>`` for the top level."""
    parts = path.removeprefix(LIBRARY_PREFIX).split("/")
    return parts[0] if len(parts) > 1 else ROOT_PACKAGE


def is_allowed(source: str, target: str) -> bool:
    """Whether library package ``source`` may import library package ``target``."""
    if ROOT_PACKAGE in (source, target) or DATA_PACKAGE in (source, target):
        return False

    if SIDE_PACKAGE in (source, target):
        return False

    if target == "providers" and source not in PROVIDER_IMPORTERS:
        return False

    return LIBRARY_LAYERS[target] < LIBRARY_LAYERS[source] or (source, target) in SAME_LAYER_IMPORTS


# ---- Tests ----


def test_library_imports_follow_the_layer_table(python_source_texts: dict[str, str]) -> None:
    known_packages = {*LIBRARY_LAYERS, SIDE_PACKAGE, DATA_PACKAGE, ROOT_PACKAGE}
    violations: list[str] = []

    for path, text in python_source_texts.items():
        if not path.startswith(LIBRARY_PREFIX):
            continue

        source = library_package(path)
        if source not in known_packages:
            violations.append(f"{path}: package {source!r} is not in the layer table")
            continue

        for module in imported_modules(path, text):
            parts = module.split(".")
            if source == SIDE_PACKAGE and parts[0] not in {
                *sys.stdlib_module_names,
                "base_harness",
            }:
                violations.append(f"{path}: {source} may not import {module}")

            if parts[0] != "base_harness" or len(parts) < 2 or parts[1] == source:
                continue

            target = parts[1]
            if target not in known_packages:
                violations.append(f"{path}: imports {module}, not in the layer table")
            elif not is_allowed(source, target):
                violations.append(f"{path}: {source} may not import {module}")

    assert violations == []


@pytest.mark.parametrize(("module", "scanned", "allowed"), RESTRICTED_IMPORTS)
def test_restricted_modules_are_imported_only_where_allowed(
    python_source_texts: dict[str, str],
    module: str,
    scanned: tuple[str, ...],
    allowed: tuple[str, ...],
) -> None:
    violations = [
        path
        for path, text in python_source_texts.items()
        if path.startswith(scanned)
        and not path.startswith(allowed)
        and any(
            name == module or name.startswith(f"{module}.") for name in imported_modules(path, text)
        )
    ]

    assert violations == []


def test_coding_packages_import_only_lower_ones(python_source_texts: dict[str, str]) -> None:
    violations: list[str] = []

    for path, text in python_source_texts.items():
        package = path.removeprefix(CODING_PREFIX).split("/")[0]
        if not path.startswith(CODING_PREFIX) or package.endswith(".py"):
            continue

        allowed = CODING_PACKAGES[: CODING_PACKAGES.index(package) + 1]
        for module in imported_modules(path, text):
            parts = module.split(".")
            if parts[0] == "coding_harness" and parts[1:2] and parts[1] not in allowed:
                violations.append(f"{path}: {package} may not import {module}")

    assert violations == []
