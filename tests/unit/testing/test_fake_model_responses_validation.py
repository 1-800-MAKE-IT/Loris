"""Unit tests for ``responses_violations``: one broken request per rule.

Contract under test (``testing/responses_validation.py``):
- a valid conversation with reasoning, a call and its output has no violation;
- each rule reports its own sentence: a missing model, too few output tokens, stored replies, a
  tool that is not a function, a forced tool, an empty input, a call without its output, an
  output without its call, a repeated ``call_id``, reasoning without its encrypted content and
  reasoning cut off from its reply.
"""

import pytest

from base_harness.testing.responses_validation import responses_violations

USER = {"type": "message", "role": "user", "content": "Go."}
REASONING = {"type": "reasoning", "summary": [], "encrypted_content": "opaque"}
CALL = {"type": "function_call", "call_id": "call_1", "name": "add", "arguments": "{}"}
OUTPUT = {"type": "function_call_output", "call_id": "call_1", "output": "3"}
VALID: dict[str, object] = {
    "model": "gpt-6.2-sol",
    "max_output_tokens": 64,
    "store": False,
    "input": [USER, REASONING, CALL, OUTPUT],
    "tools": [{"type": "function", "name": "add", "parameters": {}}],
    "tool_choice": "auto",
}


def test_a_valid_request_has_no_violation() -> None:
    assert responses_violations(VALID) == ()


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"model": ""}, "model must be"),
        ({"max_output_tokens": 8}, "at least 16"),
        ({"store": True}, "store must be false"),
        ({"tools": [{"name": "add", "input_schema": {}}]}, "must be a function"),
        ({"tools": [{"type": "function", "name": "a b", "parameters": {}}]}, "must match"),
        ({"tool_choice": "required"}, "forces tool use"),
        ({"input": []}, "non-empty list"),
        ({"input": [USER, CALL]}, "no output found"),
        ({"input": [USER, OUTPUT]}, "answers no open call"),
        ({"input": [USER, CALL, OUTPUT, CALL, OUTPUT]}, "used more than once"),
        ({"input": [USER, {"type": "reasoning"}, CALL, OUTPUT]}, "needs its encrypted_content"),
        ({"input": [USER, REASONING, USER]}, "followed by the rest of its reply"),
    ],
)
def test_each_rule_reports_its_violation(change: dict[str, object], expected: str) -> None:
    [violation] = responses_violations({**VALID, **change})

    assert expected in violation
