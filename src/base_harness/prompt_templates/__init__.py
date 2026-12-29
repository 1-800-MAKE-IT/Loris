"""The library's default Jinja prompt templates, shipped as package data.

Contract
--------
This package holds data only and defines no Python names:
- the prompt templates, ``<name>.md.j2``: the default system prompt of an agent and the
  gate's two prompts (``docs/contracts/agents.md``, "Library templates");
- ``prompt_versions.json``, the version manifest, written only by
  ``base-harness-prompts record``, never by hand (the pre-commit hook and a repository
  test check that it is current).

``base_harness.prompts.default_prompt_directory()`` locates this directory through
``importlib.resources.files``, and ``PromptLibrary`` searches it after the application's
own prompt directories.

This package does NOT import anything, and nothing may import names from it.
"""
