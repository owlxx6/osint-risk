from pathlib import Path

import httpx
import respx
from fakes import make_server_deps, sample_report
from mcp import Client

from osint.mcp_server.server import build_server

FEED = (Path(__file__).parent / "fixtures" / "feed_sample.xml").read_bytes()
EXPECTED_TOOLS = {
    "fetch_feed",
    "fetch_quakes",
    "fetch_alerts",
    "fetch_image",
    "geocode",
    "search_reports",
    "index_report",
}


async def test_all_tools_are_listed(tmp_path) -> None:
    async with Client(build_server(make_server_deps(tmp_path))) as client:
        listed = await client.list_tools()
    assert {tool.name for tool in listed.tools} == EXPECTED_TOOLS


@respx.mock
async def test_fetch_feed_returns_structured_items(tmp_path) -> None:
    respx.get("https://example.org/feed").mock(return_value=httpx.Response(200, content=FEED))
    async with Client(build_server(make_server_deps(tmp_path))) as client:
        result = await client.call_tool("fetch_feed", {"url": "https://example.org/feed"})
    assert result.is_error is False
    assert result.structured_content["items"][0]["title"].startswith("Inondations")


async def test_index_report_accepts_report_dict(tmp_path) -> None:
    deps = make_server_deps(tmp_path)
    async with Client(build_server(deps)) as client:
        result = await client.call_tool(
            "index_report", {"report": sample_report().model_dump(mode="json")}
        )
    assert result.structured_content == {"incident_id": "abc", "created": True, "merged": False}
    assert deps.reports.indexed[0].title == "Inondations à Tétouan"


@respx.mock
async def test_tool_failure_is_flagged_as_error(tmp_path) -> None:
    respx.get("https://example.org/down").mock(return_value=httpx.Response(503))
    async with Client(build_server(make_server_deps(tmp_path))) as client:
        result = await client.call_tool("fetch_feed", {"url": "https://example.org/down"})
    assert result.is_error is True
