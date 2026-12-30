"""Shared enumerations: effort level, stop reason and trace verbosity.

Contract
--------
Public names:
- ``EffortLevel(StrEnum)``: how hard a model is asked to work. Members ``LOW``, ``MEDIUM``,
  ``HIGH``, ``XHIGH`` and ``MAX`` (values ``low``, ``medium``, ``high``, ``xhigh`` and ``max``).
- ``StopReason(StrEnum)``: why a model's reply ended, whatever the provider calls it. Members
  ``COMPLETED``, ``TOOL_CALLS``, ``TRUNCATED`` (the output token limit), ``REFUSED`` and
  ``CONTEXT_WINDOW_EXCEEDED``.
- ``TraceVerbosity(StrEnum)``: how much the trace logs show. Members ``SILENT``,
  ``SUMMARY`` and ``FULL`` (values ``silent``, ``summary`` and ``full``). There is no
  ``off``: PyYAML reads a bare ``off`` as the boolean false, which strict validation
  rejects.

Invariants:
- This module is the ONLY definition of each enumeration; other packages import or
  re-export these classes and never redefine the values.
- Member names are the values upper-cased, so they read the same in Python, YAML and events.
- Being ``StrEnum``s, members compare equal to their string values and serialise as
  plain strings. Strict JSON-mode validation accepts the string value from YAML
  (``effort: xhigh``); code passes the member itself.

This module does NOT decide which effort a role uses (that lives in YAML settings), map a
provider's own stop reasons (the providers do) or render traces (``observability`` does).
"""

from enum import StrEnum


class EffortLevel(StrEnum):
    """How hard a model is asked to work."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    XHIGH = "xhigh"
    MAX = "max"


class StopReason(StrEnum):
    """Why a model's reply ended."""

    COMPLETED = "completed"
    TOOL_CALLS = "tool_calls"
    TRUNCATED = "truncated"
    REFUSED = "refused"
    CONTEXT_WINDOW_EXCEEDED = "context_window_exceeded"


class TraceVerbosity(StrEnum):
    """How much detail the readable trace logs show."""

    SILENT = "silent"
    SUMMARY = "summary"
    FULL = "full"
