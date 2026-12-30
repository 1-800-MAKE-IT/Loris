"""Models: the one model call wrapper, with its settings and request values.

Contract
--------
Every model call of an agent goes through ``ModelClient.call``: it checks the model against
the provider's table, reserves budget, asks the injected provider for the reply, records
usage and cost, emits events and turns unusable replies into errors.

This package re-exports exactly, from its modules:
- ``model_settings.py``: ``ModelSettings``;
- ``model_request.py``: ``ModelRequest`` and ``ModelResponse``;
- ``model_client.py``: ``ModelClient``.

Layer 3: it imports ``errors``, ``types``, ``config``, ``runtime``, ``observability``,
``providers`` and ``pydantic``. It knows no vendor and imports no SDK: translation, SDK
clients and retries belong to the providers.
"""

from base_harness.models.model_client import ModelClient
from base_harness.models.model_request import ModelRequest, ModelResponse
from base_harness.models.model_settings import ModelSettings

__all__ = ["ModelClient", "ModelRequest", "ModelResponse", "ModelSettings"]
