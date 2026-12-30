"""The ``web_search`` tool: five results from Tavily, with short extracts.

Contract
--------
- ``WebSearchArguments``: ``{query}``.
- ``web_search_definition(api_key, *, transport=None) -> ToolDefinition``. The tool returns each
  result's title, address and extract. ``transport`` replaces the network in tests.

Errors the model can act on: no connection, an HTTP error status (only the status is shown) and
an answer that is not what Tavily documents. The key is sent to Tavily alone and is in no error.

It is one POST request, so it uses ``httpx``, which the library's SDKs already need. Tavily's own
client would add two more packages.

This module does NOT read whole pages.
"""

from typing import Final

import httpx
from pydantic import BaseModel, Field, ValidationError

from base_harness.config import HarnessDataModel
from base_harness.errors import ToolExecutionError
from base_harness.tools import NoConfiguration, ToolDefinition
from base_harness.types import ToolName
from coding_harness.tools.output_limits import keep_start_and_end

_ADDRESS: Final = "https://api.tavily.com/search"
_RESULT_COUNT: Final = 5
_TIMEOUT_SECONDS: Final = 30


class WebSearchArguments(HarnessDataModel):
    """The input of the ``web_search`` tool."""

    query: str = Field(min_length=1)


# ---- Tavily's answer: only the fields used here, so that new ones do no harm ----


class _SearchResult(BaseModel):
    title: str
    url: str
    content: str


class _SearchAnswer(BaseModel):
    results: list[_SearchResult]


# ---- The tool ----


def web_search_definition(
    api_key: str, *, transport: httpx.AsyncBaseTransport | None = None
) -> ToolDefinition[WebSearchArguments, NoConfiguration]:
    """Return the ``web_search`` tool with this Tavily key."""

    async def search(arguments: WebSearchArguments, _: NoConfiguration) -> str:
        """Ask Tavily and return the results as text."""
        try:
            async with httpx.AsyncClient(transport=transport, timeout=_TIMEOUT_SECONDS) as client:
                response = await client.post(
                    _ADDRESS,
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={"query": arguments.query, "max_results": _RESULT_COUNT},
                )
        except httpx.HTTPError as error:
            raise ToolExecutionError(f"The web search failed: {type(error).__name__}.") from error

        if not response.is_success:
            raise ToolExecutionError(f"The web search failed: HTTP status {response.status_code}.")

        try:
            answer = _SearchAnswer.model_validate_json(response.content)
        except ValidationError as error:
            raise ToolExecutionError("The web search gave an unreadable answer.") from error

        results = [f"{item.title}\n{item.url}\n{item.content}" for item in answer.results]

        return keep_start_and_end("\n\n".join(results) or "No results.")

    return ToolDefinition(
        name=ToolName("web_search"),
        description="Search the web. You get titles, addresses and short extracts.",
        arguments_model=WebSearchArguments,
        configuration_model=NoConfiguration,
        function=search,
    )
