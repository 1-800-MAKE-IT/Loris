"""Scripted replies in the OpenAI Responses format: the whole response, and its stream.

Contract
--------
- ``complete_response(response, *, model) -> dict``: the Responses API object for a
  ``SimulatedResponse``, whose blocks and stop reason are written in the Messages format:
  - ``text`` becomes an assistant ``message`` item, ``tool_use`` a ``function_call`` item (the
    block's id is its ``call_id``) and ``thinking`` a ``reasoning`` item: its
    signature, if any, is the ``encrypted_content`` (OpenAI), and its text, if any, the plain
    ``content`` (DeepSeek);
  - stop reason ``"refusal"`` adds a message with a refusal part; ``"max_tokens"`` gives status
    ``incomplete``; ``None`` (a cut-off stream) gives status ``in_progress``; any other gives
    ``completed``;
  - ``usage`` counts cached tokens inside ``input_tokens``, as OpenAI does.
- ``response_events(response) -> bytes``: the Server-Sent Events of that object:
  ``response.created``, one ``response.output_text.delta`` per text and one
  ``response.output_item.done`` per item, and the final event, which holds the whole response.
  A response still ``in_progress`` has no final event.

Invariants
----------
- JSON-ready dicts; the input is never changed. No I/O.
"""

import json
import uuid
from collections.abc import Mapping
from typing import cast

from base_harness.testing.simulated_responses import SimulatedResponse
from base_harness.testing.stream_encoding import framed_events
from base_harness.testing.testing_errors import InvalidSimulationError

type JsonObject = dict[str, object]

REFUSAL_PART: Mapping[str, object] = {"type": "refusal", "refusal": "I can't help with that."}


# ---- The whole response -----------------------------------------------------------------


def complete_response(response: SimulatedResponse, *, model: str) -> JsonObject:
    """A fresh, JSON-ready Responses API object for ``response``."""
    output = [_output_item(block) for block in response.content]
    status, incomplete_details = "completed", None

    if response.stop_reason == "refusal":
        output.append(_message_item(REFUSAL_PART))
    elif response.stop_reason == "max_tokens":
        status, incomplete_details = "incomplete", {"reason": "max_output_tokens"}
    elif response.stop_reason is None:
        status = "in_progress"

    return {
        "id": "resp_" + uuid.uuid4().hex,
        "object": "response",
        "created_at": 0,
        "status": status,
        "error": None,
        "incomplete_details": incomplete_details,
        "instructions": None,
        "metadata": {},
        "model": model,
        "output": output,
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "usage": _usage(cast(Mapping[str, int], response.usage)),
    }


# ---- The stream -------------------------------------------------------------------------


def response_events(response: JsonObject) -> bytes:
    """The stream events of ``response`` as one Server-Sent Events byte stream."""
    items = cast(list[JsonObject], response["output"])
    started = {**response, "status": "in_progress", "output": [], "usage": None}

    events: list[JsonObject] = [{"type": "response.created", "response": started}]

    for index, item in enumerate(items):
        events.extend(_text_delta(index, item))
        events.append({"type": "response.output_item.done", "output_index": index, "item": item})

    if response["status"] != "in_progress":
        events.append({"type": f"response.{response['status']}", "response": response})

    return framed_events(
        [{**event, "sequence_number": number} for number, event in enumerate(events)]
    )


def _text_delta(index: int, item: JsonObject) -> list[JsonObject]:
    """The text of a message item, whole, as one delta event; none for any other item."""
    if item["type"] != "message":
        return []

    return [
        {
            "type": "response.output_text.delta",
            "output_index": index,
            "content_index": content_index,
            "item_id": item["id"],
            "delta": part["text"],
            "logprobs": [],
        }
        for content_index, part in enumerate(cast(list[JsonObject], item["content"]))
        if part["type"] == "output_text"
    ]


# ---- Items and usage --------------------------------------------------------------------


def _output_item(block: Mapping[str, object]) -> JsonObject:
    """One scripted block as an output item."""
    match block["type"]:
        case "text":
            return _message_item({"type": "output_text", "text": block["text"], "annotations": []})

        case "tool_use":
            return {
                "id": f"fc_{block['id']}",
                "type": "function_call",
                "call_id": block["id"],
                "name": block["name"],
                "arguments": _arguments_text(block["input"]),
                "status": "completed",
            }

        case "thinking":
            return _reasoning_item(str(block["thinking"]), str(block["signature"]))

        case other:
            raise InvalidSimulationError(f"Cannot write a {other!r} block as a response item.")


def _arguments_text(arguments: object) -> str:
    """The arguments as JSON; a string is sent as it is, to script a model's broken JSON."""
    return arguments if isinstance(arguments, str) else json.dumps(arguments, ensure_ascii=False)


def _reasoning_item(text: str, signature: str) -> JsonObject:
    """Reasoning, encrypted or in plain text."""
    item: JsonObject = {"id": "rs_" + uuid.uuid4().hex, "type": "reasoning", "summary": []}

    if signature:
        item["encrypted_content"] = signature

    if text:
        item["content"] = [{"type": "reasoning_text", "text": text}]

    return item


def _message_item(part: Mapping[str, object]) -> JsonObject:
    """An assistant message holding one part."""
    return {
        "id": "msg_" + uuid.uuid4().hex,
        "type": "message",
        "role": "assistant",
        "status": "completed",
        "content": [dict(part)],
    }


def _usage(usage: Mapping[str, int]) -> JsonObject:
    """The Messages counts as OpenAI reports them: cached tokens are part of the input."""
    cache_read = usage.get("cache_read_input_tokens", 0)
    cache_write = usage.get("cache_creation_input_tokens", 0)
    input_tokens = usage["input_tokens"] + cache_read + cache_write

    return {
        "input_tokens": input_tokens,
        "input_tokens_details": {"cached_tokens": cache_read, "cache_write_tokens": cache_write},
        "output_tokens": usage["output_tokens"],
        "output_tokens_details": {"reasoning_tokens": 0},
        "total_tokens": input_tokens + usage["output_tokens"],
    }
