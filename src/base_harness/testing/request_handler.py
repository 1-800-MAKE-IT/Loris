"""The stdlib HTTP server and request handler that play a model provider for the real SDKs.

Contract
--------
- ``FakeModelHttpServer(policy, journal)``: a
  ``ThreadingHTTPServer`` bound to ``127.0.0.1`` on a free port, serving each
  connection with ``FakeModelRequestHandler`` on a daemon thread. It holds ``policy``
  and ``journal`` as public attributes for its handlers.
- ``FakeModelRequestHandler``: HTTP/1.1 (keep-alive), access logs silenced.
  ``do_POST`` answers one request, in order:
  1. it reads exactly ``Content-Length`` bytes first, so the connection stays usable;
  2. ``route_request(path)``; no route gives 404 and a journal failure;
  3. invalid JSON, or a body that is not an object, gives 400 ``invalid_request_error``
     and a journal failure;
  4. it builds the ``RecordedRequest`` and records it in the journal;
  5. ``wire_answers.build_answer`` checks the request, asks the policy and encodes its reply.
     Any exception it raises gives 500 with ``x-should-retry: false``, so the SDK never
     retries a test bug, and a journal failure with the exception text;
  6. it writes the answer: ``Content-Length`` and the whole body at once.

Invariants
----------
- Only the loopback interface is ever bound.
- Subclassing the standard library server and handler is the only inheritance here.
"""

import json
from collections.abc import Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import cast

from base_harness.testing.recorded_request import RecordedRequest
from base_harness.testing.request_journal import RequestJournal
from base_harness.testing.simulated_errors import SimulatedError, invalid_request
from base_harness.testing.simulated_policies import SimulatedModelPolicy
from base_harness.testing.wire_answers import build_answer, error_answer
from base_harness.testing.wire_surfaces import WireSurface, route_request

LOOPBACK_ADDRESS = ("127.0.0.1", 0)


# ---- The server -------------------------------------------------------------------------


class FakeModelHttpServer(ThreadingHTTPServer):
    """A threaded loopback HTTP server that carries the policy and the journal."""

    daemon_threads = True

    def __init__(self, policy: SimulatedModelPolicy, journal: RequestJournal) -> None:
        super().__init__(LOOPBACK_ADDRESS, FakeModelRequestHandler)
        self.policy = policy
        self.journal = journal


# ---- The handler ------------------------------------------------------------------------


class FakeModelRequestHandler(BaseHTTPRequestHandler):
    """Answers each POST the way the real provider would, as the policy decides."""

    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        """Silenced: the journal is the record of every request."""

    def do_POST(self) -> None:
        """Read, route, parse and record one request, then validate and answer it."""
        server = cast(FakeModelHttpServer, self.server)

        # ---- 1. Read the whole body first, so the connection stays usable ------------
        raw_body = self.rfile.read(int(self.headers["Content-Length"]))

        # ---- 2. Route ----------------------------------------------------------------
        routed_request = route_request(self.path)
        if routed_request is None:
            description = f"No fake model route for POST {self.path}."
            self._refuse(server, SimulatedError(404, "not_found_error", description, {}))
            return

        # ---- 3. Parse ----------------------------------------------------------------
        try:
            body = json.loads(raw_body)
        except ValueError as error:
            self._refuse(server, invalid_request(f"The request body is not valid JSON: {error}"))
            return

        if not isinstance(body, dict):
            self._refuse(server, invalid_request("The request body must be a JSON object."))
            return

        # ---- 4. Record ---------------------------------------------------------------
        is_runtime = routed_request.surface is WireSurface.BEDROCK_RUNTIME
        streaming = routed_request.runtime_streaming if is_runtime else body.get("stream") is True
        request = RecordedRequest(
            surface=routed_request.surface,
            path=self.path,
            headers={name.lower(): value for name, value in self.headers.items()},
            body=body,
            streaming=streaming,
        )
        server.journal.record_request(request)

        # ---- 5. Validate, ask the policy and build the answer, all guarded ------------
        try:
            answer = build_answer(request, server.policy, server.journal)
        except Exception as error:
            description = f"The fake model server raised {type(error).__name__}: {error}"
            no_retry = {"x-should-retry": "false"}
            self._refuse(server, SimulatedError(500, "api_error", description, no_retry))
            return

        # ---- 6. Write ----------------------------------------------------------------
        self._send(*answer)

    # ---- Writing ------------------------------------------------------------------------

    def _refuse(self, server: FakeModelHttpServer, error: SimulatedError) -> None:
        """Record ``error``'s message as a journal failure, then answer with ``error``."""
        server.journal.record_failure(error.message)

        self._send(*error_answer(error))

    def _send(
        self, status: int, content_type: str, body: bytes, headers: Mapping[str, str]
    ) -> None:
        """Write the status, the headers and the whole body at once."""
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))

        for name, value in headers.items():
            self.send_header(name, value)

        self.end_headers()
        self.wfile.write(body)
