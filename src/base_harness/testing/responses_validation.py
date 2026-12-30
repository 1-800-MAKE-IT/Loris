"""The rules of the OpenAI Responses format that catch our agent loop's bugs.

Contract
--------
``responses_violations(body) -> tuple[str, ...]`` returns one sentence per broken rule
(describing its first offence), in rule order:
1. ``model`` is a non-empty string, and ``max_output_tokens`` an int of at least 16.
2. ``store`` is ``False``: the harness keeps the conversation, OpenAI keeps nothing.
3. Every tool is a function with a well-formed name, and ``tool_choice``, if present, is
   ``"auto"`` or ``"none"``.
4. ``input`` is a non-empty list. When it is not, this is the last sentence.
5. Every ``function_call`` is answered by exactly one later ``function_call_output``, every
   output answers an earlier call, and no two calls share a ``call_id``.
6. Every ``reasoning`` item holds its ``encrypted_content`` or, as DeepSeek writes it, its plain
   ``content`` (nothing is stored, so it could not be looked up), and is followed by another
   item of the same reply.

Invariants
----------
- Pure: it never mutates the body. Items are JSON objects, as the SDK sends them.

The Messages format has its own rules, in ``request_validation`` and ``message_validation``.
"""

from collections.abc import Mapping, Sequence
from typing import cast

from base_harness.testing.request_validation import ALLOWED_TOOL_CHOICE_TYPES, TOOL_NAME_PATTERN

MINIMUM_OUTPUT_TOKENS = 16
REPLY_ITEM_TYPES = ("message", "function_call", "reasoning")

type Items = Sequence[Mapping[str, object]]


# ---- Entry point ------------------------------------------------------------------------


def responses_violations(body: Mapping[str, object]) -> tuple[str, ...]:
    """One sentence per broken rule; ``()`` when the request is valid."""
    sentences = [_limits_violation(body), _store_violation(body), _tools_violation(body)]

    items = body.get("input")
    if isinstance(items, list) and items:
        sentences.append(_call_pairing_violation(cast(Items, items)))
        sentences.append(_reasoning_violation(cast(Items, items)))
    else:
        sentences.append("input must be a non-empty list.")

    return tuple(sentence for sentence in sentences if sentence is not None)


# ---- Rules 1 to 3: the request ----------------------------------------------------------


def _limits_violation(body: Mapping[str, object]) -> str | None:
    """Rule 1: a non-empty string ``model`` and a large enough ``max_output_tokens``."""
    model = body.get("model")
    if not isinstance(model, str) or not model:
        return f"model must be a non-empty string, got {model!r}."

    maximum = body.get("max_output_tokens")
    if not isinstance(maximum, int) or maximum < MINIMUM_OUTPUT_TOKENS:
        return f"max_output_tokens must be at least {MINIMUM_OUTPUT_TOKENS}, got {maximum!r}."

    return None


def _store_violation(body: Mapping[str, object]) -> str | None:
    """Rule 2: nothing is stored."""
    return None if body.get("store") is False else "store must be false."


def _tools_violation(body: Mapping[str, object]) -> str | None:
    """Rule 3: well-formed function tools, never forced."""
    for tool in cast(Items, body.get("tools", ())):
        name = tool.get("name")

        if tool.get("type") != "function" or not isinstance(tool.get("parameters"), dict):
            return f"tool {name!r} must be a function with parameters."

        if not isinstance(name, str) or TOOL_NAME_PATTERN.fullmatch(name) is None:
            return f"tool name {name!r} must match {TOOL_NAME_PATTERN.pattern}."

    if body.get("tool_choice", "auto") not in ALLOWED_TOOL_CHOICE_TYPES:
        return f"tool_choice {body['tool_choice']!r} forces tool use; use 'auto' or 'none'."

    return None


# ---- Rules 5 and 6: the conversation ----------------------------------------------------


def _call_pairing_violation(items: Items) -> str | None:
    """Rule 5: every call answered once, later, and no orphaned output."""
    waiting: set[object] = set()
    seen: set[object] = set()

    for index, item in enumerate(items):
        call_id = item.get("call_id")

        if item.get("type") == "function_call":
            if call_id in seen:
                return f"input[{index}]: call_id {call_id!r} is used more than once."

            seen.add(call_id)
            waiting.add(call_id)

        elif item.get("type") == "function_call_output":
            if call_id not in waiting:
                return f"input[{index}]: the output for {call_id!r} answers no open call."

            waiting.remove(call_id)

    if waiting:
        return f"no output found for the function calls {sorted(map(str, waiting))}."

    return None


def _reasoning_violation(items: Items) -> str | None:
    """Rule 6: reasoning is sent back whole, with the rest of its reply."""
    for index, item in enumerate(items):
        if item.get("type") != "reasoning":
            continue

        if not item.get("encrypted_content") and not item.get("content"):
            return f"input[{index}]: a reasoning item needs its content, encrypted or plain."

        following = items[index + 1] if index + 1 < len(items) else {}
        if following.get("type") not in REPLY_ITEM_TYPES or following.get("role") == "user":
            return f"input[{index}]: a reasoning item must be followed by the rest of its reply."

    return None
