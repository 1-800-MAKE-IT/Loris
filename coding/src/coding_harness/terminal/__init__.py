"""Terminal: how a person, or a script, uses the coding harness.

Contract
--------
Modules:
- ``one_shot.py``: one task, one answer, for scripts;
- ``interactive_chat.py``: the chat a person has, from the first prompt to the last;
- ``slash_commands.py``: ``/new``, ``/chats`` and the other commands of that chat;
- ``user_input.py``: reads messages and approvals from the keyboard;
- ``screen.py``: shows everything, with ``markdown_blocks.py`` and ``tool_text.py`` for the text;
- ``interrupts.py``: Ctrl+C stops the work and not the program.

The top layer of the coding harness: it imports ``application``, ``chats`` and the layers below,
and nothing imports it but ``cli.py``.

This package does NOT parse command lines (``cli.py`` does) or know the model.
"""
