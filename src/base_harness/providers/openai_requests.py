"""A neutral request written in the OpenAI Responses format.

Contract
--------
Internal to ``providers``. Public name:
- ``responses_parameters(request, *, provider_name) -> dict[str, object]`` is pure and returns
  the arguments of the SDK's ``responses.create``:
  - ``model``: the entry's ``wire_name``; ``max_output_tokens``; ``store: False``, so OpenAI
    keeps nothing and the whole conversation is sent each time;
  - ``instructions``: the system prompt;
  - ``input``: the conversation as items. A user text is a ``user`` message and a tool result a
    ``function_call_output``. An assistant message whose ``native_reply`` names
    ``provider_name`` is that reply's items, unchanged; any other is rebuilt as ``assistant``
    messages and ``function_call`` items;
  - ``tools`` and ``tool_choice: "auto"``, only when there are tools (never forced). ``strict``
    is off: strict mode refuses the schemas of optional arguments, and the harness validates
    arguments itself;
  - ``include: ["reasoning.encrypted_content"]`` when the entry's ``reasoning`` is true, so the
    reply holds its reasoning in a form that can be sent back (DeepSeek ignores this and always
    returns it as plain text);
  - ``reasoning: {"effort"}`` when effort is set;
  - ``text: {"format"}`` for structured output.
- The format has no error flag, so a failed tool result starts with ``Error: ``.
- The prompt cache needs no markers here: OpenAI places them by itself.

Invariants: the request is never changed.

This module does NOT call the API or read replies (``openai_replies.py``).
"""

import json

from base_harness.providers.completion import CompletionRequest
from base_harness.types import (
    ConversationMessage,
    TextBlock,
    ToolCallBlock,
    ToolResultBlock,
)

type JsonObject = dict[str, object]

# ---- The whole request ----


def responses_parameters(request: CompletionRequest, *, provider_name: str) -> JsonObject:
    """Return the Responses API parameters of ``request``."""
    parameters: JsonObject = {
        "model": request.model.wire_name,
        "max_output_tokens": request.max_tokens,
        "store": False,
        "instructions": request.system_prompt,
        "input": [
            item for message in request.messages for item in _message_items(message, provider_name)
        ],
    }

    # ---- Tools, never forced ----
    if request.tools:
        parameters["tools"] = [
            {
                "type": "function",
                "name": tool.name,
                "description": tool.description,
                "parameters": dict(tool.input_schema),
                "strict": False,
            }
            for tool in request.tools
        ]
        parameters["tool_choice"] = "auto"

    # ---- Reasoning, effort and structured output ----
    if request.model.reasoning:
        parameters["include"] = ["reasoning.encrypted_content"]

    if request.effort is not None:
        parameters["reasoning"] = {"effort": request.effort.value}

    if request.output_schema is not None:
        parameters["text"] = {
            "format": {
                "type": "json_schema",
                "name": "output",
                "schema": dict(request.output_schema),
                "strict": True,
            }
        }

    return parameters


# ---- Messages and blocks ----


def _message_items(message: ConversationMessage, provider_name: str) -> list[JsonObject]:
    """Return the input items of ``message``."""
    if message["role"] == "assistant" and message["native_reply"]["provider_name"] == provider_name:
        return message["native_reply"]["content"]

    return [_item(block, message["role"]) for block in message["content"]]


def _arguments_text(arguments: dict[str, object] | str) -> str:
    """Return a call's arguments as text; what is not a JSON object is text already."""
    return arguments if isinstance(arguments, str) else json.dumps(arguments, ensure_ascii=False)


def _item(block: TextBlock | ToolCallBlock | ToolResultBlock, role: str) -> JsonObject:
    """Return one block as an input item."""
    match block["type"]:
        case "text":
            return {"type": "message", "role": role, "content": block["text"]}

        case "tool_call":
            return {
                "type": "function_call",
                "call_id": block["tool_call_identifier"],
                "name": block["tool_name"],
                "arguments": _arguments_text(block["arguments"]),
            }

        case "tool_result":
            prefix = "Error: " if block["is_error"] else ""
            return {
                "type": "function_call_output",
                "call_id": block["tool_call_identifier"],
                "output": prefix + block["content"],
            }
