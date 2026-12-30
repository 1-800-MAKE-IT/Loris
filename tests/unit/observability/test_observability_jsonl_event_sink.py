"""Unit test for ``JsonlEventSink`` on a real file in ``tmp_path``.

Contract under test
-------------------
- Each handled event becomes one JSON object on its own line, whose ``"event"`` key is
  ``event_name(event)``, with the scope and every other field of the event (here the
  ``scope`` dict and a ``TokenUsage`` as a dict of its five counts).

- A line is in the file as soon as ``handle`` returns, and a second sink on the same path
  appends to it. The sink creates missing parent directories.
- An event after ``close``, and a path that cannot be opened, raise ``ConfigurationError``.
"""

import dataclasses
import json
from pathlib import Path

import pytest

from base_harness.errors import ConfigurationError
from base_harness.observability import (
    EventScope,
    JsonlEventSink,
    ModelCallCompleted,
    StructuredOutputAccepted,
    event_name,
)
from base_harness.types import (
    AgentName,
    ModelIdentifier,
    RunIdentifier,
    StopReason,
    ThreadId,
    TokenUsage,
)

SCOPE = EventScope(ThreadId("thread-1"), RunIdentifier("run-1"), (AgentName("analyst"),))
COMPLETED = ModelCallCompleted(
    SCOPE, 12.5, ModelIdentifier("claude-opus-5-5"), "bedrock",
    TokenUsage(input_tokens=1, output_tokens=2), None, 0.75, StopReason.COMPLETED, "Café.", None,
)  # fmt: skip
ACCEPTED = StructuredOutputAccepted(SCOPE, 13.0, "AnalysisReport")


def test_two_events_give_two_json_lines_with_their_event_name(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "events.jsonl"
    sink = JsonlEventSink(path)

    sink.handle(COMPLETED)
    first_line = path.read_text("utf-8")  # Flushed at once: a crash loses no event.
    sink.close()

    second_sink = JsonlEventSink(path)
    second_sink.handle(ACCEPTED)
    second_sink.close()

    assert "Café." in first_line
    [first, second] = [json.loads(line) for line in path.read_text("utf-8").splitlines()]
    assert first == json.loads(first_line)
    assert first["event"] == event_name(COMPLETED) == "model_call_completed"
    assert second["event"] == event_name(ACCEPTED) == "structured_output_accepted"
    assert first["scope"] == {
        "thread_id": "thread-1",
        "run_identifier": "run-1",
        "agent_path": ["analyst"],
    }
    assert first["usage"] == dataclasses.asdict(COMPLETED.usage)
    assert set(first) == {"event", *(field.name for field in dataclasses.fields(COMPLETED))}
    assert b"\r" not in path.read_bytes()
    assert second["output_model_name"] == "AnalysisReport"


def test_an_unusual_character_is_escaped_and_a_closed_or_unusable_file_raises(
    tmp_path: Path,
) -> None:
    path = tmp_path / "events.jsonl"
    sink = JsonlEventSink(path)
    sink.handle(dataclasses.replace(ACCEPTED, output_model_name="\ud800"))
    sink.close()

    assert json.loads(path.read_text("utf-8"))["output_model_name"] == "\ud800"
    with pytest.raises(ConfigurationError, match="after it was closed"):
        sink.handle(ACCEPTED)
    with pytest.raises(ConfigurationError, match="cannot be opened"):
        JsonlEventSink(tmp_path)
