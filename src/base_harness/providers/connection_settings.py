"""What every provider connection shares: timeouts, the endpoint address rule and the API key.

Contract
--------
Public names:
- ``TimeoutSettings(HarnessSettings)``: ``request_timeout_seconds`` and
  ``connect_timeout_seconds`` (both ``> 0``), the only definition of the SDK client timeouts.
- ``EndpointAddress``: the field type of every ``base_url``: an ``http`` or ``https`` URL with
  a host, a valid port if any, no query or fragment, and no whitespace or non-printable
  characters. A violation raises ``ValueError`` stating the rule, never the value.
- ``read_api_key(variable: str | None, *, provider_name: str) -> str``: the key held by that
  environment variable. ``ModelAuthenticationError`` names the variable when it is unset or
  empty. ``None`` means the server needs no key and gives ``KEYLESS_PLACEHOLDER``.

Invariants:
- The key goes straight into the SDK client. It is never logged, stored or put in an error.
- The result is never ``None``: a client given no key would look for one by itself, and could
  send one company's key to another.

This module does NOT build SDK clients.
"""

import os
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import AfterValidator, Field

from base_harness.config import HarnessSettings
from base_harness.errors import ModelAuthenticationError

KEYLESS_PLACEHOLDER = "no-key-needed"

# ---- Timeouts ----


class TimeoutSettings(HarnessSettings):
    """SDK client timeouts, the same on every provider."""

    request_timeout_seconds: float = Field(
        default=600.0,
        gt=0,
        description=(
            "Seconds each read, write or connection-pool wait may take, per operation; not "
            "a cap on a whole request (a stream that keeps sending data never times out)."
        ),
    )
    connect_timeout_seconds: float = Field(
        default=10.0, gt=0, description="Seconds to wait for a connection to the endpoint."
    )


# ---- The endpoint address ----

_ENDPOINT_ADDRESS_SCHEMES = ("http", "https")
_ENDPOINT_ADDRESS_RULE = (
    "base_url must be an http or https URL with a host, a valid port if any, no query or "
    "fragment, and no whitespace or non-printable characters, for example "
    "https://host/path."
)


def _require_endpoint_address(address: str) -> str:
    """Require a well-formed http(s) endpoint address (the message never echoes it)."""
    if not address.isprintable() or any(character.isspace() for character in address):
        raise ValueError(_ENDPOINT_ADDRESS_RULE)

    try:
        parts = urlsplit(address)
        host = parts.hostname
        # Reading the port raises ValueError for a non-numeric or out-of-range port.
        parts.port  # noqa: B018
    except ValueError:
        raise ValueError(_ENDPOINT_ADDRESS_RULE) from None

    if parts.scheme not in _ENDPOINT_ADDRESS_SCHEMES or not host:
        raise ValueError(_ENDPOINT_ADDRESS_RULE)

    if "?" in address or "#" in address:
        raise ValueError(_ENDPOINT_ADDRESS_RULE)

    return address


# A classic alias (not a PEP 695 ``type`` alias), so Pydantic inlines it.
EndpointAddress = Annotated[str, AfterValidator(_require_endpoint_address)]


# ---- The API key ----


def read_api_key(variable: str | None, *, provider_name: str) -> str:
    """Return the key held by the environment variable ``variable``; ``None``: no key needed."""
    if variable is None:
        return KEYLESS_PLACEHOLDER

    api_key = os.environ.get(variable)

    if not api_key:
        raise ModelAuthenticationError(
            f"{provider_name}: the environment variable {variable} holds no API key.",
            hint=f"Set {variable} in the environment.",
            details={"provider_name": provider_name},
        )

    return api_key
