"""Terminal: how a person, or a script, uses the coding harness.

Contract
--------
Modules:
- ``one_shot.py``: one task, one answer, for scripts;
- ``interactive_chat.py``: the chat a person has, from the first prompt to the last;
- ``terminal_chat.py``: one open chat;
- ``command_names.py``, ``slash_commands.py``, ``chat_commands.py`` and ``model_command.py``: the
  commands, with ``menu.py`` to pick from a list and ``next_step.py`` for what follows;
- ``user_input.py``: reads messages and approvals from the keyboard;
- ``screen.py``: shows everything, with ``banner.py``, and ``markdown_blocks.py`` and
  ``tool_text.py`` for the text;
- ``response_view.py``: a response while it is made, from ``trace_recorder.py``, ``trace.py``,
  ``trace_view.py``, ``live_region.py``, ``summary_line.py``, ``context_bar.py`` and ``look.py``;
- ``interrupts.py``: Ctrl+C stops the work and not the program.

The top layer of the coding harness: it imports ``application``, ``chats`` and the layers below,
and nothing imports it but ``cli.py``.

This package does NOT parse command lines (``cli.py`` does) or know the model.
"""
