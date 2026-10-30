import httpx
import pytest
import respx
from fakes import make_server_deps
from mcp import Client

from osint.agents.mcp_client import ToolClient, ToolError
from osint.mcp_server.server import build_server


async def test_call_returns_structured_content(tmp_path) -> None:
    async with Client(build_server(make_server_deps(tmp_path))) as client:
        result = await ToolClient(client).call("search_reports", {"text": "séisme"})
    assert result == {"hits": []}


@respx.mock
async def test_call_raises_tool_error(tmp_path) -> None:
    respx.get("https://example.org/down").mock(return_value=httpx.Response(503))
    async with Client(build_server(make_server_deps(tmp_path))) as client:
        with pytest.raises(ToolError, match="fetch_feed"):
            await ToolClient(client).call("fetch_feed", {"url": "https://example.org/down"})


async def test_tool_specs_filters_and_keeps_schema(tmp_path) -> None:
    async with Client(build_server(make_server_deps(tmp_path))) as client:
        specs = await ToolClient(client).tool_specs(["search_reports", "fetch_quakes"])
    assert {spec.name for spec in specs} == {"search_reports", "fetch_quakes"}
    search = next(spec for spec in specs if spec.name == "search_reports")
    assert "text" in search.parameters["properties"]
    assert search.description
