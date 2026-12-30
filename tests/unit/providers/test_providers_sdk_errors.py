"""Unit tests for the one map from an HTTP status to a catalogue error.

Contract under test (``providers/sdk_errors.py``):
- ``error_for_status`` gives the documented error for each status, 200 included (an error
  inside a stream that began well), and the area base ``ModelError`` for any other;
- the message is ``"<provider name>: <text>"`` and the details hold the provider's name.
That each SDK's exceptions reach this map is tested against the fake server,
in ``tests/integration/providers`` and ``tests/integration/models``.
"""

import pytest

from base_harness.errors import (
    ModelAuthenticationError,
    ModelConnectionError,
    ModelError,
    ModelNotFoundError,
    ModelOverloadedError,
    ModelRateLimitError,
    ModelRequestInvalidError,
)
from base_harness.providers.sdk_errors import error_for_status


@pytest.mark.parametrize(
    ("status", "error_type"),
    [
        (200, ModelOverloadedError),
        (400, ModelRequestInvalidError),
        (401, ModelAuthenticationError),
        (402, ModelError),
        (403, ModelAuthenticationError),
        (404, ModelNotFoundError),
        (408, ModelConnectionError),
        (409, ModelError),
        (413, ModelRequestInvalidError),
        (422, ModelRequestInvalidError),
        (429, ModelRateLimitError),
        (431, ModelRequestInvalidError),
        (500, ModelOverloadedError),
        (529, ModelOverloadedError),
    ],
)
def test_each_status_has_its_error(status: int, error_type: type[ModelError]) -> None:
    error = error_for_status(status, "It failed.", provider_name="deepseek")

    assert type(error) is error_type
    assert error.message == "deepseek: It failed."
    assert dict(error.details) == {"provider_name": "deepseek"}
