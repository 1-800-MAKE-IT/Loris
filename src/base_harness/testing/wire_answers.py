"""What the fake server answers: validate the request, ask the policy, encode its reply.

Contract
--------
- ``HttpAnswer``: ``(status, content type, body, headers)``.
- ``build_answer(request, policy, journal) -> HttpAnswer``, in the format of the request's
  surface:
  1. the surface's rules (``message_validation`` and ``request_validation``, or
     ``responses_validation``). Any violation gives 400 ``invalid_request_error``, its sentences
     joined by ``"; "``, and a journal failure, without asking the policy. Bedrock-runtime
     bodies carry no ``model``, so the path's model id is checked in its place;
  2. ``policy.respond(request)``. A ``SimulatedError`` becomes its status, headers and body;
  3. a reply becomes the format's whole object as JSON or, when streaming, Server-Sent Events
     (AWS eventstream frames on BEDROCK_RUNTIME).
- ``error_answer(error) -> HttpAnswer``: the answer for a ``SimulatedError``.

Errors
------
- Whatever validation, the policy or the encoding raises propagates: ``request_handler``
  guards the call.

This module does no HTTP.
"""

import json
from collections.abc import Mapping

from base_harness.testing.aws_event_stream import encode_message_as_event_stream_frames
from base_harness.testing.message_validation import message_violations
from base_harness.testing.recorded_request import RecordedRequest
from base_harness.testing.request_journal import RequestJournal
from base_harness.testing.request_validation import request_violations
from base_harness.testing.responses_encoding import complete_response, response_events
from base_harness.testing.responses_validation import responses_violations
from base_harness.testing.simulated_errors import SimulatedError, error_body, invalid_request
from base_harness.testing.simulated_policies import SimulatedModelPolicy
from base_harness.testing.simulated_responses import SimulatedResponse, complete_message
from base_harness.testing.stream_encoding import server_sent_events
from base_harness.testing.wire_surfaces import WireSurface

JSON_CONTENT_TYPE = "application/json"
SERVER_SENT_EVENTS_CONTENT_TYPE = "text/event-stream"
AWS_EVENT_STREAM_CONTENT_TYPE = "application/vnd.amazon.eventstream"

type HttpAnswer = tuple[int, str, bytes, Mapping[str, str]]


# ---- Entry points -----------------------------------------------------------------------


def build_answer(
    request: RecordedRequest, policy: SimulatedModelPolicy, journal: RequestJournal
) -> HttpAnswer:
    """Validate the request, ask the policy and encode its reply."""
    violations = _violations(request)
    if violations:
        error = invalid_request("; ".join(violations))
        journal.record_failure(error.message)
        return error_answer(error)

    reply = policy.respond(request)
    if isinstance(reply, SimulatedError):
        return error_answer(reply)

    if request.surface is WireSurface.OPENAI_RESPONSES:
        return _responses_answer(request, reply)

    return _messages_answer(request, reply)


def error_answer(error: SimulatedError) -> HttpAnswer:
    """``error``'s status, its headers and its error body."""
    return error.status, JSON_CONTENT_TYPE, _json_bytes(error_body(error)), error.headers


# ---- One answer per format --------------------------------------------------------------


def _violations(request: RecordedRequest) -> tuple[str, ...]:
    """The broken rules of the request's own format."""
    if request.surface is WireSurface.OPENAI_RESPONSES:
        return responses_violations(request.body)

    body = {**request.body, "model": request.model_identifier}

    return message_violations(body) + request_violations(body, surface=request.surface)


def _responses_answer(request: RecordedRequest, reply: SimulatedResponse) -> HttpAnswer:
    """``reply`` in the OpenAI Responses format."""
    response = complete_response(reply, model=request.model_identifier)

    if request.streaming:
        return 200, SERVER_SENT_EVENTS_CONTENT_TYPE, response_events(response), {}

    return 200, JSON_CONTENT_TYPE, _json_bytes(response), {}


def _messages_answer(request: RecordedRequest, reply: SimulatedResponse) -> HttpAnswer:
    """``reply`` in the Anthropic Messages format."""
    message = complete_message(reply, model=request.model_identifier)

    if not request.streaming:
        return 200, JSON_CONTENT_TYPE, _json_bytes(message), {}

    if request.surface is WireSurface.BEDROCK_RUNTIME:
        frames = encode_message_as_event_stream_frames(message)
        return 200, AWS_EVENT_STREAM_CONTENT_TYPE, b"".join(frames), {}

    return 200, SERVER_SENT_EVENTS_CONTENT_TYPE, server_sent_events(message), {}


def _json_bytes(payload: object) -> bytes:
    """``payload`` as UTF-8 JSON."""
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")
