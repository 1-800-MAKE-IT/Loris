"""The four wire surfaces through which the real SDKs reach a model, told apart by path.

Contract
--------
- ``WireSurface``: ``ANTHROPIC`` (the Anthropic API, ``AsyncAnthropic``),
  ``BEDROCK_MANTLE`` (Bedrock's Messages-compatible endpoint,
  ``AsyncAnthropicBedrockMantle``), ``BEDROCK_RUNTIME`` (Bedrock's InvokeModel API,
  ``AsyncAnthropicBedrock``) or ``OPENAI_RESPONSES`` (the OpenAI Responses API,
  ``AsyncOpenAI``). The first three speak the Messages format.
- ``RoutedRequest``: frozen dataclass ``{surface, path_model_identifier,
  runtime_streaming}``. ``path_model_identifier`` is the URL-decoded model id of a
  bedrock-runtime path (``None`` elsewhere); ``runtime_streaming`` is ``True`` only for
  ``/model/{id}/invoke-with-response-stream``.
- ``route_request(path) -> RoutedRequest | None`` (POST paths only):
  ``/v1/messages`` is ANTHROPIC, ``/anthropic/v1/messages`` is BEDROCK_MANTLE,
  ``/v1/responses`` is OPENAI_RESPONSES, and
  ``/model/{id}/invoke`` or ``/model/{id}/invoke-with-response-stream`` is
  BEDROCK_RUNTIME. Any other path gives ``None``.
- ``base_url_for(surface, port) -> str``: ``http://127.0.0.1:<port>``, with the suffix
  ``/anthropic`` on BEDROCK_MANTLE and ``/v1`` on OPENAI_RESPONSES, as the real base URLs.

Invariants
----------
- A request's surface depends on its path only, never on its headers.
- Only the loopback address ever appears in a base URL.

This module does no HTTP and reads no bodies (see ``request_handler``).
"""

from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import unquote

LOOPBACK_ORIGIN = "http://127.0.0.1"
MESSAGES_PATH = "/v1/messages"
MANTLE_BASE_PATH = "/anthropic"
OPENAI_BASE_PATH = "/v1"
RESPONSES_PATH = "/responses"
RUNTIME_PATH_PREFIX = "/model/"
RUNTIME_INVOKE_OPERATION = "invoke"
RUNTIME_STREAM_OPERATION = "invoke-with-response-stream"


# ---- Values -----------------------------------------------------------------------------


class WireSurface(StrEnum):
    """One of the four ways a real SDK reaches a model."""

    ANTHROPIC = "anthropic"
    BEDROCK_MANTLE = "bedrock_mantle"
    BEDROCK_RUNTIME = "bedrock_runtime"
    OPENAI_RESPONSES = "openai_responses"


@dataclass(frozen=True, slots=True)
class RoutedRequest:
    """What the path of a POST request says about it."""

    surface: WireSurface
    path_model_identifier: str | None
    runtime_streaming: bool


# ---- Routing ----------------------------------------------------------------------------


def route_request(path: str) -> RoutedRequest | None:
    """Route a POST path, as sent, to its surface; ``None`` for any other path."""
    if path == MESSAGES_PATH:
        return RoutedRequest(WireSurface.ANTHROPIC, None, runtime_streaming=False)

    if path == MANTLE_BASE_PATH + MESSAGES_PATH:
        return RoutedRequest(WireSurface.BEDROCK_MANTLE, None, runtime_streaming=False)

    if path == OPENAI_BASE_PATH + RESPONSES_PATH:
        return RoutedRequest(WireSurface.OPENAI_RESPONSES, None, runtime_streaming=False)

    if not path.startswith(RUNTIME_PATH_PREFIX):
        return None

    encoded_model, _separator, operation = path.removeprefix(RUNTIME_PATH_PREFIX).partition("/")
    if operation not in (RUNTIME_INVOKE_OPERATION, RUNTIME_STREAM_OPERATION):
        return None

    return RoutedRequest(
        WireSurface.BEDROCK_RUNTIME,
        unquote(encoded_model),
        runtime_streaming=operation == RUNTIME_STREAM_OPERATION,
    )


# ---- Base URLs --------------------------------------------------------------------------


def base_url_for(surface: WireSurface, port: int) -> str:
    """The base URL to give the SDK client of ``surface`` for a server on ``port``."""
    if surface is WireSurface.BEDROCK_MANTLE:
        return f"{LOOPBACK_ORIGIN}:{port}{MANTLE_BASE_PATH}"

    if surface is WireSurface.OPENAI_RESPONSES:
        return f"{LOOPBACK_ORIGIN}:{port}{OPENAI_BASE_PATH}"

    return f"{LOOPBACK_ORIGIN}:{port}"
