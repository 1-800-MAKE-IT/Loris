"""A neutral request written in the Anthropic Messages format.

Contract
--------
Internal to ``providers``. Public name:
- ``messages_parameters(request, *, provider_name, cache_lifetime) -> dict[str, object]`` is
  pure and returns the arguments of the SDK's ``messages.stream``:
  - ``model``: the entry's ``wire_name``; ``max_tokens``;
  - ``system``: one text block;
  - ``messages``: each user message as ``text`` and ``tool_result`` blocks. An assistant
    message whose ``native_reply`` names ``provider_name`` is that reply, unchanged; any other
    is rebuilt as ``text`` and ``tool_use`` blocks. An ``input`` must be an object, so
    arguments that are not one are wrapped as ``{"invalid_arguments": <text>}``;
  - ``tools`` and ``tool_choice: {"type": "auto"}``, only when there are tools (tool choice is
    never forced);
  - ``thinking: {"type": "adaptive"}`` when the entry's ``reasoning`` is true;
  - ``output_config``, holding ``effort`` and the structured output ``format`` when they are
    set; omitted when neither is.
- With a ``cache_lifetime``, two blocks carry a cache marker: the system block, which covers
  the tools and the system prompt, and the last block of the last message, which moves with
  the conversation. Every endpoint accepts markers on blocks, while the top-level
  ``cache_control`` field is not supported everywhere.

Invariants: the request is never changed: every block that gets a marker is a new dict.

This module does NOT call the API or read replies (``anthropic_replies.py``).
"""

from base_harness.providers.completion import CompletionRequest
from base_harness.types import (
    AssistantMessage,
    ConversationMessage,
    TextBlock,
    ToolCallBlock,
    ToolResultBlock,
)

type JsonObject = dict[str, object]

# ---- The whole request ----


def messages_parameters(
    request: CompletionRequest, *, provider_name: str, cache_lifetime: str | None
) -> JsonObject:
    """Return the Messages API parameters of ``request``."""
    system_block: JsonObject = {"type": "text", "text": request.system_prompt}
    messages = [_message(message, provider_name) for message in request.messages]

    # ---- The two cache markers: the system prompt, and the end of the conversation ----
    if cache_lifetime is not None:
        cache_control = {"type": "ephemeral", "ttl": cache_lifetime}
        system_block["cache_control"] = cache_control

        # The last message is always the user's, so its blocks were built just above.
        _role, last_content = messages[-1]
        last_content[-1]["cache_control"] = cache_control

    parameters: JsonObject = {
        "model": request.model.wire_name,
        "max_tokens": request.max_tokens,
        "system": [system_block],
        "messages": [{"role": role, "content": content} for role, content in messages],
    }

    # ---- Tools, never forced ----
    if request.tools:
        parameters["tools"] = [
            {
                "name": tool.name,
                "description": tool.description,
                "input_schema": dict(tool.input_schema),
            }
            for tool in request.tools
        ]
        parameters["tool_choice"] = {"type": "auto"}

    # ---- Reasoning, effort and structured output ----
    if request.model.reasoning:
        parameters["thinking"] = {"type": "adaptive"}

    output_config: JsonObject = {}

    if request.effort is not None:
        output_config["effort"] = request.effort.value

    if request.output_schema is not None:
        output_config["format"] = {"type": "json_schema", "schema": dict(request.output_schema)}

    if output_config:
        parameters["output_config"] = output_config

    return parameters


# ---- Messages and blocks ----


def _message(message: ConversationMessage, provider_name: str) -> tuple[str, list[JsonObject]]:
    """Return the role and the blocks of ``message`` in the Messages format."""
    if message["role"] == "assistant" and _is_own_reply(message, provider_name):
        return "assistant", message["native_reply"]["content"]

    return message["role"], [_block(block) for block in message["content"]]


def _is_own_reply(message: AssistantMessage, provider_name: str) -> bool:
    """Whether this provider wrote ``message``."""
    return message["native_reply"]["provider_name"] == provider_name


def _block(block: TextBlock | ToolCallBlock | ToolResultBlock) -> JsonObject:
    """Return one block in the Messages format."""
    match block["type"]:
        case "text":
            return {"type": "text", "text": block["text"]}

        case "tool_call":
            arguments = block["arguments"]

            return {
                "type": "tool_use",
                "id": block["tool_call_identifier"],
                "name": block["tool_name"],
                "input": {"invalid_arguments": arguments}
                if isinstance(arguments, str)
                else arguments,
            }

        case "tool_result":
            return {
                "type": "tool_result",
                "tool_use_id": block["tool_call_identifier"],
                "content": block["content"],
                "is_error": block["is_error"],
            }
