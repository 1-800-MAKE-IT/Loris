"""Tools: what the coding agent can do, each tool a function over a workspace.

Contract
--------
Re-exports, from ``coding_tools.py``:
- ``coding_tools``: every tool of the main agent, bound and ready to run;
- ``reading_tool_definitions``: the tools that only read, for the explorer.

Layer 2 of the coding harness: it imports ``workspace`` and the library. One module per tool:
``bash_tool``, ``read_file_tool``, ``edit_file_tool``, ``write_file_tool``, ``search_files_tool``
and ``web_search_tool``. ``file_text`` and ``output_limits`` hold what they share.

This package does NOT decide whether a call is allowed (``conversation.permissions`` does).
"""

from coding_harness.tools.coding_tools import coding_tools, reading_tool_definitions

__all__ = ["coding_tools", "reading_tool_definitions"]
