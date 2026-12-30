"""Terminal: how a person, or a script, uses the coding harness.

Contract
--------
Modules:
- ``one_shot.py``: one task, one answer, for scripts;
- ``tool_text.py``: a tool call on one line, safe to print.

The top layer of the coding harness: it imports ``application``, ``chats`` and the layers below,
and nothing imports it but ``cli.py``.

This package does NOT parse command lines (``cli.py`` does) or know the model.
"""
