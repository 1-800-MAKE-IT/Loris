"""The error the fake Claude test support raises for a reply it cannot send.

Contract
--------
- ``InvalidSimulationError``: a simulated message holds a content block type the stream
  encoder cannot stream. It subclasses the built-in ``AssertionError``, so pytest reports
  it as a failed test and it can never be mistaken for a library ``HarnessError``.

The policies raise plain ``AssertionError``. This module defines no behaviour and imports
nothing.
"""


class InvalidSimulationError(AssertionError):
    """A simulated message cannot be encoded."""
