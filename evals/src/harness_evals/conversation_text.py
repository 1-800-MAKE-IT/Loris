"""A chat as plain text, for a person or an agent to read.

Contract
--------
``conversation_text(turns) -> str``: every entry under a numbered heading,
``===== 12. model =====``: its text, its tool calls with their arguments, or a tool's result in
full. Line breaks in arguments are real ones, so that a search finds the lines of a script.

What the model reasoned is not in it: the providers do not show it.

This is pure. It does NOT shorten anything: whoever reads it searches it.
"""

import json
from collections.abc import Mapping, Sequence

from base_harness.types import text_of_message, tool_calls_in_message
from coding_harness.chats import Turn


def conversation_text(turns: Sequence[Turn]) -> str:
    """Return the chat as text."""
    entries = [entry for turn in turns for entry in turn.entries]
    parts: list[str] = []

    for number, entry in enumerate(entries, start=1):
        parts.append(f"===== {number}. {entry['origin']} =====")

        if text := text_of_message(entry["message"]):
            parts.append(text)

        for call in tool_calls_in_message(entry["message"]):
            parts.append(f"--> {call.tool_name}")
            parts.append(_arguments_text(call.arguments))

        for block in entry["message"]["content"]:
            if block["type"] == "tool_result":
                parts.append(block["content"])

    return "\n".join(parts) + "\n"


def _arguments_text(arguments: Mapping[str, object] | str) -> str:
    """Return a call's arguments with real line breaks."""
    if isinstance(arguments, str):
        return arguments

    return json.dumps(dict(arguments), indent=2, ensure_ascii=False).replace("\\n", "\n")
