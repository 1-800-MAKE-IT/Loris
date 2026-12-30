"""The transcript the gate verifier reads: one plain entry per message block, tail kept.

Contract
--------
Public name:
- ``render_transcript(messages, *, max_characters) -> str`` writes one entry per block,
  joined with newlines. The further lines of an entry are indented, so no text inside the
  conversation can pass for another entry or for a heading of the review prompt:
  - a ``text`` block gives ``USER: <text>`` or ``ASSISTANT: <text>``, by the message's
    role;
  - a ``tool_call`` block gives ``TOOL CALL <name> <arguments as sorted JSON>``, non-ASCII
    text kept;
  - a ``tool_result`` block gives ``TOOL RESULT: <content>``, or
    ``TOOL RESULT (error): <content>`` when ``is_error`` is true (the library's tool
    results always hold string content);
  When the result is longer than ``max_characters``, it keeps the **last**
  ``max_characters`` characters, after the line
  ``[earlier transcript truncated]`` and indented like the entry it cuts into.

Inputs: the graph state's messages. The model's reasoning is not one of their blocks, so it
never reaches the verifier.

This module does NOT call the verifier or render the review prompt (``gate_node.py``).
"""

import json
from collections.abc import Sequence
from typing import Final

from base_harness.types import ConversationMessage

_CONTINUATION: Final = "\n    "

_TRUNCATION_PREFIX: Final = "[earlier transcript truncated]" + _CONTINUATION

# ---- Transcript ----


def render_transcript(messages: Sequence[ConversationMessage], *, max_characters: int) -> str:
    """Return one entry per block of ``messages``, keeping the last ``max_characters``."""
    entries: list[str] = []

    for message in messages:
        speaker = message["role"].upper()

        for block in message["content"]:
            if block["type"] == "text":
                entries.append(f"{speaker}: {block['text']}")

            elif block["type"] == "tool_call":
                arguments_json = json.dumps(block["arguments"], sort_keys=True, ensure_ascii=False)
                entries.append(f"TOOL CALL {block['tool_name']} {arguments_json}")

            elif block["type"] == "tool_result":
                label = "TOOL RESULT (error)" if block["is_error"] else "TOOL RESULT"
                entries.append(f"{label}: {block['content']}")

    transcript = "\n".join(_CONTINUATION.join(entry.splitlines()) for entry in entries)

    # ---- Truncation: keep the tail ----
    if len(transcript) <= max_characters:
        return transcript

    return _TRUNCATION_PREFIX + transcript[-max_characters:]
