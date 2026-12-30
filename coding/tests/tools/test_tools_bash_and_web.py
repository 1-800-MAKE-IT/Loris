"""``bash`` over real processes, ``web_search`` over a fake network, and the set of tools.

Contract under test (``bash_tool.py``, ``web_search_tool.py``, ``coding_tools.py``):
- a command's output comes with its exit code or the reason it was stopped, and a failing
  command is not a tool error;
- long output loses its middle, never its end;
- a search sends the key in a header only, and no error shows it;
- ``web_search`` exists only with a key.
"""

import json
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
import pytest

from base_harness.tools import BoundTool, NoConfiguration, ToolOutcome
from coding_harness.tools import coding_tools
from coding_harness.tools.web_search_tool import web_search_definition
from coding_harness.workspace import LocalWorkspace

type ToolCaller = Callable[..., Awaitable[ToolOutcome]]


# ---- bash ----


@pytest.mark.parametrize(
    ("arguments", "content"),
    [
        ({"command": "printf 'a\\r\\nb\\n'; exit 2"}, "a\nb\n[exit code 2]"),
        ({"command": "true"}, "(no output)\n[exit code 0]"),
        (
            {"command": "echo start; sleep 20", "timeout_seconds": 1},
            "start\n[killed: still running after 1 seconds]",
        ),
    ],
)
async def test_a_command_gives_its_output_and_ending(
    call_tool: ToolCaller, arguments: dict[str, Any], content: str
) -> None:
    assert await call_tool("bash", **arguments) == ToolOutcome(content, is_error=False)


async def test_long_output_keeps_its_start_and_its_end(call_tool: ToolCaller) -> None:
    outcome = await call_tool("bash", command="echo first; seq 100000; echo last")

    assert outcome.content.startswith("first\n1\n")
    assert outcome.content.endswith("100000\nlast\n[exit code 0]")
    assert "characters left out" in outcome.content
    assert len(outcome.content) < 16_100


# ---- web_search ----


async def test_a_web_search_returns_its_results() -> None:
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        result = {"title": "T", "url": "https://example.com", "content": "C", "score": 0.9}
        return httpx.Response(200, json={"results": [result], "response_time": 1})

    definition = web_search_definition("canary-key", transport=httpx.MockTransport(answer))
    outcome = await BoundTool(definition, NoConfiguration()).invoke({"query": "q"}, {})

    [request] = requests
    assert outcome == ToolOutcome("T\nhttps://example.com\nC", is_error=False)
    assert str(request.url) == "https://api.tavily.com/search"
    assert request.headers["Authorization"] == "Bearer canary-key"
    assert json.loads(request.content) == {"query": "q", "max_results": 5}


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (httpx.Response(401, json={"detail": "canary-key is wrong"}), "HTTP status 401"),
        (httpx.Response(200, text="<html>"), "unreadable answer"),
        (httpx.ConnectError("canary-key"), "ConnectError"),
    ],
)
async def test_a_failed_web_search_is_explained_without_the_key(
    response: httpx.Response | httpx.ConnectError, reason: str
) -> None:
    def answer(_: httpx.Request) -> httpx.Response:
        if isinstance(response, httpx.ConnectError):
            raise response
        return response

    definition = web_search_definition("canary-key", transport=httpx.MockTransport(answer))
    outcome = await BoundTool(definition, NoConfiguration()).invoke({"query": "q"}, {})

    assert outcome.is_error
    assert reason in outcome.content
    assert "canary-key" not in outcome.content


# ---- The set ----


def test_web_search_exists_only_with_a_key(workspace: LocalWorkspace) -> None:
    def names(key: str | None) -> set[str]:
        return {str(tool.name) for tool in coding_tools(workspace, web_search_key=key)}

    without_key = names(None)

    assert without_key == {"bash", "edit_file", "read_file", "search_files", "write_file"}
    assert names("key") == without_key | {"web_search"}
