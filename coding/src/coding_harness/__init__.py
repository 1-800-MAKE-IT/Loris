"""``coding_harness``: a lean terminal coding agent built on ``base_harness``.

Contract
--------
Packages, lowest layer first; each imports only the ones above it in this list, and the
library:
- ``workspace``: running programs and reading and writing files, on this machine or elsewhere;
- ``tools``: the coding tools, over a workspace;
- ``conversation``: a chat's state and graph: one turn, approvals and compaction;
- ``chats``: stored chats: list, open, send, repair and branch;
- ``application``: the settings and the composition root;
- ``terminal``: the interactive chat.
``configs/providers`` holds the shipped provider files.

This package re-exports nothing: import from its packages.
"""
